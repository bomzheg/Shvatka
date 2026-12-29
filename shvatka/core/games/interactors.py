import logging
import typing
from dataclasses import dataclass
from datetime import datetime

from shvatka.core.games.adapters import (
    GameFileReader,
    GameKeysReader,
    GamePlayDao,
    GameStatReader,
)
from shvatka.core.games.dto import (
    CurrentHintsAndKeys,
    GameStatWithBonuses,
    MyRole,
    PassedLevels,
)
from shvatka.core.games.game_play import schedule_first_hint
from shvatka.core.games.results import build_results_table, resolve_bonus_levels
from shvatka.core.interfaces.clients.file_storage import FileGateway
from shvatka.core.interfaces.current_game import CurrentGameProvider
from shvatka.core.interfaces.dal.game_play import GamePlayerDao
from shvatka.core.interfaces.dal.organizer import OrgByPlayerGetter
from shvatka.core.interfaces.dal.waiver import WaiverGetter
from shvatka.core.interfaces.identity import IdentityProvider
from shvatka.core.interfaces.printer import TablePrinter
from shvatka.core.interfaces.scheduler import Scheduler
from shvatka.core.models import dto, enums
from shvatka.core.models.dto.hints import VerifiableFileMeta
from shvatka.core.services.game_stat import (
    get_game_stat,
    get_game_stat_with_hints,
    get_typed_keys,
)
from shvatka.core.services.key import KeyProcessor, TimerProcessor
from shvatka.core.services.organizers import get_by_player_or_none, get_spying_orgs
from shvatka.core.utils import exceptions
from shvatka.core.utils.datetime_utils import tz_utc
from shvatka.core.views.game import (
    AnyViewTask,
    DuplicateKey,
    EffectsKey,
    GameFinished,
    GameFinishedByAll,
    GameLogEvent,
    GameLogType,
    InputContainer,
    LevelLeft,
    LevelUp,
    SendPuzzle,
    ShowEffects,
    ShowTasks,
    ViewSender,
    WrongKey,
)
from shvatka.infrastructure.scheduler import SchedulerContainer

logger = logging.getLogger(__name__)


class GameKeysReaderInteractor:
    def __init__(self, dao: GameKeysReader) -> None:
        self.dao = dao

    async def __call__(
        self, game_id: int, identity: IdentityProvider
    ) -> dict[int, list[dto.KeyTime]]:
        game = await self.dao.get_by_id(game_id)
        keys = await get_typed_keys(game, identity, self.dao)
        return {t.id: k for t, k in keys.items()}


class GameStatReaderInteractor:
    def __init__(self, dao: GameStatReader) -> None:
        self.dao = dao

    async def __call__(self, game_id: int, identity: IdentityProvider) -> GameStatWithBonuses:
        player = await identity.get_required_player()
        game = await self.dao.get_by_id(game_id)
        stat = await get_game_stat_with_hints(game, player, self.dao)
        bonuses = await self.dao.get_game_bonuses_by_teams(game)
        return GameStatWithBonuses(
            level_times=stat.level_times,
            bonuses={
                team.id: resolve_bonus_levels(lts, bonuses[team.id])
                for team, lts in stat.level_times.items()
                if bonuses.get(team.id)
            },
        )


class GameResultsFileInteractor:
    def __init__(self, dao: GameStatReader, printer: TablePrinter) -> None:
        self.dao = dao
        self.printer = printer

    async def __call__(self, game_id: int, identity: IdentityProvider) -> typing.BinaryIO:
        game = await self.dao.get_full(game_id)
        game_stat = await get_game_stat(game, identity, self.dao)
        bonuses = await self.dao.get_game_bonuses_by_teams(game)
        return self.printer.print_table(build_results_table(game, game_stat, bonuses))


class GameFileReaderInteractor:
    def __init__(
        self,
        dao: GameFileReader,
        file_gateway: FileGateway,
        current_game: CurrentGameProvider,
        game_play_dao: GamePlayDao,
        org_dao: OrgByPlayerGetter,
    ) -> None:
        self.file_gateway = file_gateway
        self.dao = dao
        self.current_game = current_game
        self.game_play_dao = game_play_dao
        self.org_dao = org_dao

    async def __call__(
        self, guid: str, game_id: int, identity: IdentityProvider
    ) -> VerifiableFileMeta:
        if await self.is_guid_in_release(game_id, guid):
            # a release is promo: its banner is public, even for guests
            return await self.dao.get_by_guid(guid)
        player = await identity.get_required_player()
        game = await self.dao.get_full(game_id)
        if (
            game.author.id == player.id
            or game.is_complete()
            or await self.can_view_scenario(game, player)
        ):
            if not await self.dao.is_game_file(game_id, guid):
                raise exceptions.FileNotFound(
                    text=f"There is no file with uuid {guid} associated with game id {game_id}",
                    game=game,
                    user=await identity.get_user(),
                    player=player,
                )
        elif game.is_started():
            if not await self.is_guid_available_to_team(identity, guid):
                raise exceptions.NotAuthorizedForEdit(
                    permission_name="game_file_read",
                    text=f"There is no file with uuid {guid} associated "
                    f"with game id {game_id} and available now",
                    game=game,
                    user=await identity.get_user(),
                    player=player,
                )
        else:
            raise exceptions.NotAuthorizedForEdit(
                permission_name="game_file_read",
                player=player,
                game=game,
                user=await identity.get_user(),
            )

        return await self.dao.get_by_guid(guid)

    async def can_view_scenario(self, game: dto.Game, player: dto.Player) -> bool:
        org = await self.org_dao.get_by_player_or_none(game=game, player=player)
        return org is not None and not org.deleted and org.view_scenario

    async def is_guid_in_release(self, game_id: int, guid: str) -> bool:
        release = await self.dao.get_release(game_id)
        if release is None:
            return False
        return guid in release.get_guids()

    async def is_guid_available_to_team(self, identity: IdentityProvider, guid: str) -> bool:
        return (
            await self.is_guid_in_current_hint(identity, guid)
            or await self.is_guid_in_applied_effects(identity, guid)
            or await self.is_guid_in_passed_levels(identity, guid)
        )

    async def is_guid_in_current_hint(self, identity: IdentityProvider, guid: str) -> bool:
        hints_ = await self.game_play_dao.get_current_hints(identity)
        return guid in hints_.get_guids()

    async def is_guid_in_passed_levels(self, identity: IdentityProvider, guid: str) -> bool:
        passed = await self.game_play_dao.get_passed_levels(identity)
        return guid in passed.get_guids()

    async def is_guid_in_applied_effects(self, identity: IdentityProvider, guid: str) -> bool:
        effects = await self.game_play_dao.get_effects(identity)
        guids = {g for e in effects for g in e.effects.get_guids()}
        return guid in guids


@dataclass(kw_only=True, slots=True, frozen=True)
class GamePlayRoleReader:
    current_game: CurrentGameProvider
    waiver_dao: WaiverGetter
    org_dao: OrgByPlayerGetter

    async def __call__(self, identity: IdentityProvider) -> MyRole:
        game = await self.current_game.get_required_game()
        team = await identity.get_team()
        player = await identity.get_player()
        if team is not None and player is not None:
            waiver = await self.waiver_dao.get_player_waiver(player=player, team=team, game=game)
            played = waiver.played if waiver else None
        else:
            played = None
        if player is not None:
            org = await get_by_player_or_none(player=player, game=game, dao=self.org_dao)
        else:
            org = None
        return MyRole(
            team=team,
            waiver_vote=played,
            org=org,
        )


@dataclass(kw_only=True, slots=True, frozen=True)
class GamePlayReaderInteractor:
    current_game: CurrentGameProvider
    game_play_dao: GamePlayDao

    async def __call__(self, identity: IdentityProvider) -> CurrentHintsAndKeys:
        hints_ = await self.game_play_dao.get_current_hints(identity)
        events = await self.game_play_dao.get_events(identity)
        keys = await self.game_play_dao.get_team_typed_keys(identity)
        game = await self.current_game.get_required_full_game()
        level_numbers_by_name_id = {level.name_id: level.number_in_game for level in game.levels}
        return CurrentHintsAndKeys(
            game_id=hints_.game_id,
            branches=hints_.branches,
            is_finished=hints_.is_finished,
            typed_keys=keys,
            events=events,
            level_numbers_by_name_id=level_numbers_by_name_id,
        )


@dataclass(kw_only=True, slots=True, frozen=True)
class PassedLevelsReaderInteractor:
    game_play_dao: GamePlayDao

    async def __call__(self, identity: IdentityProvider) -> PassedLevels:
        return await self.game_play_dao.get_passed_levels(identity)


@dataclass(kw_only=True)
class GamePlayBaseInteractor:
    dao: GamePlayerDao
    sender: ViewSender
    scheduler: Scheduler
    current_game: CurrentGameProvider

    async def all_teams_finished(self, game: dto.FullGame) -> ShowTasks:
        tasks = ShowTasks()
        await self.dao.finish(game)
        tasks.log.append(GameLogEvent(GameLogType.GAME_FINISHED, {"game": game.name}))
        for team in await self.dao.get_played_teams(game):
            tasks.view.append(GameFinishedByAll(team=team))
        return tasks

    async def process_level_up(
        self,
        input_container: InputContainer,
        team: dto.Team,
        game: dto.FullGame,
        previous: dto.Position,
    ) -> ShowTasks:
        """
        :param previous: the team's position before the level up
        """
        tasks = ShowTasks()
        position = await self.dao.get_position(team, game)
        if position.is_finished:
            # two teams finishing at once must not both see the other one still playing
            await self.dao.lock_game_progress(game)
            tasks.view.append(GameFinished(team=team, input_container=input_container))
            if await self.dao.is_all_team_finished(game):
                tasks.extend(await self.all_teams_finished(game))
            return tasks
        for branch in position.left_since(previous):
            tasks.view.append(LevelLeft(team=team, level=game.levels[branch.level_number]))
        for branch in position.opened_since(previous):
            tasks.extend(await self.process_opened_level(team, game, branch))
        return tasks

    async def process_opened_level(
        self,
        team: dto.Team,
        game: dto.FullGame,
        lt: dto.LevelTime,
    ) -> ShowTasks:
        tasks = ShowTasks()
        next_level = game.levels[lt.level_number]

        tasks.view.append(SendPuzzle(team=team, level=next_level))
        await schedule_first_hint(
            scheduler=self.scheduler,
            team=team,
            next_level=next_level,
            lt_id=lt.id,
            level_started_at=lt.start_at,
        )
        level_up_event = LevelUp(
            team=team, new_level=next_level, orgs_list=await get_spying_orgs(game, self.dao)
        )
        tasks.org.append(level_up_event)
        return tasks


@dataclass(kw_only=True)
class CheckKeyInteractor(GamePlayBaseInteractor):
    key_processor: KeyProcessor

    async def __call__(
        self,
        key: str,
        input_container: InputContainer,
        identity: IdentityProvider,
    ) -> list[AnyViewTask]:
        """
        Проверяет введённый игроком ключ. Может случиться несколько исходов:
        - ключ неверный - просто записываем его в лог и уведомляем команду
        - ключ верный, но уже был введён ранее - записываем в лог и уведомляем команду
        - ключ верный, но ещё не все ключи найдены - записываем в лог, уведомляем команду
        - ключ верный и больше на уровне не осталось ненайденных ключей:
          * уровень не последний - переводим команду на следующий уровень, уведомляем оргов,
            присылаем команде новую загадку, планируем отправку подсказки
          * уровень последний - поздравляем команду с завершением игры
          * уровень последний и все команды финишировали - помечаем игру законченной,
            пишем в лог игры уведомление о финале, уведомляем команды

        :param key: Введённый ключ.
        :param identity: Идентичность игрока, который ввёл ключ
        :param input_container: штуковина связанная со вьюхой
        """
        now = datetime.now(tz=tz_utc)
        game = await self.current_game.get_required_full_game()
        player = await identity.get_required_player()
        team = await identity.get_required_team()
        if not await self.current_game.is_player_played(identity):
            raise exceptions.WaiverError(
                team=team, game=game, player=player, text="игрок не заявлен на игру, но ввёл ключ"
            )

        # until the commit below, no other key or timer of this team is processed:
        # each of them has to see the level this one may have moved the team to
        await self.dao.lock_team_progress(team, game)
        position = await self.dao.get_position(team, game)
        new_key = await self.key_processor.check_key(key=key, player=player, team=team, now=now)
        if new_key is None:
            return []
        level = game.levels[new_key.level_number] if position.is_parallel else None
        tasks = ShowTasks(view=self.view_(new_key, input_container, level))
        if not new_key.is_duplicate and new_key.parsed_key.effect.moves_team():
            tasks.extend(
                await self.process_level_up(
                    input_container=input_container,
                    team=team,
                    game=game,
                    previous=position,
                )
            )
        # nothing is shown until this lands: until now the tasks are only a list
        await self.dao.commit()
        await self.sender.show_later(tasks)
        return tasks.view

    @staticmethod
    def view_(
        new_key: dto.InsertedKey,
        input_container: InputContainer,
        level: dto.Level | None = None,
    ) -> list[AnyViewTask]:
        if new_key.is_duplicate:
            # if duplicate - only show info about doubles, do not repeat bonuses or other effects
            return [DuplicateKey(key=new_key, input_container=input_container)]
        match new_key.type_:
            case enums.KeyType.wrong:
                return [WrongKey(key=new_key, input_container=input_container)]
            case (
                enums.KeyType.effects
                | enums.KeyType.bonus
                | enums.KeyType.simple
                | enums.KeyType.game_bonus
            ):
                return [
                    EffectsKey(
                        key=new_key,
                        effects=new_key.parsed_key.effect,
                        input_container=input_container,
                        level=None if new_key.type_ == enums.KeyType.game_bonus else level,
                    )
                ]
            case _:
                typing.assert_never(new_key.type_)


@dataclass(kw_only=True)
class GamePlayTimerInteractor(GamePlayBaseInteractor):
    processor: TimerProcessor

    async def __call__(
        self,
        team_id: int,
        now: datetime,
        started_level_time_id: int,
        input_container: SchedulerContainer,
    ) -> None:
        team = await self.dao.get_by_id(team_id)
        game = await self.current_game.get_required_full_game()
        # held until the commit below, as for a typed key
        await self.dao.lock_team_progress(team, game)
        position = await self.dao.get_position(team, game)
        effects_list = await self.processor.process(
            team=team,
            now=now,
            started_level_time_id=started_level_time_id,
        )

        if not effects_list:
            logger.warning(
                "no effects after processing for team %s on lt %s", team_id, started_level_time_id
            )
            return

        level_time = await self.dao.get_level_time_by_id(started_level_time_id, team, game)
        level = game.levels[level_time.level_number] if position.is_parallel else None
        tasks = ShowTasks()
        last_event: dto.GameEvent | None = None
        for effects in effects_list:
            last_event = await self.dao.save_event(
                team=team,
                game=game,
                level_time=level_time,
                effects=effects,
            )
            tasks.view.append(
                ShowEffects(
                    team=team, effects=effects, input_container=input_container, level=level
                )
            )
        if last_event is not None:
            await self.dao.save_timer(level_time, last_event)
        if any(effects.moves_team() for effects in effects_list):
            tasks.extend(
                await self.process_level_up(
                    input_container=input_container,
                    team=team,
                    game=game,
                    previous=position,
                )
            )
        await self.dao.commit()
        await self.sender.show_later(tasks)
