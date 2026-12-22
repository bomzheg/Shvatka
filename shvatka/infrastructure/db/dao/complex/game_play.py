from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from shvatka.core.interfaces.dal.game_play import GamePlayerDao, GamePreparer
from shvatka.core.interfaces.dal.level_times import GameStarter
from shvatka.core.models import dto, enums
from shvatka.core.models.dto import action, scn
from shvatka.infrastructure.db.dao.holder import HolderDao


@dataclass
class GamePreparerImpl(GamePreparer):
    dao: HolderDao

    async def delete_poll_data(self) -> None:
        return await self.dao.poll.delete_all()

    async def get_agree_teams(self, game: dto.Game) -> Iterable[dto.Team]:
        return await self.dao.waiver.get_played_teams(game)

    async def get_orgs(
        self, game: dto.Game, with_deleted: bool = False
    ) -> list[dto.SecondaryOrganizer]:
        return await self.dao.organizer.get_orgs(game)

    async def get_poll_msg(self, team: dto.Team, game: dto.Game) -> int | None:
        chat_id = team.get_chat_id()
        assert chat_id is not None
        return await self.dao.poll.get_poll_msg_id(chat_id=chat_id, game_id=game.id)


@dataclass
class GameStarterImpl(GameStarter):
    dao: HolderDao

    async def set_game_started(self, game: dto.Game) -> None:
        return await self.dao.game.set_started(game)

    async def get_played_teams(self, game: dto.Game) -> Iterable[dto.Team]:
        return await self.dao.waiver.get_played_teams(game)

    async def set_to_level(
        self,
        team: dto.Team,
        game: dto.Game,
        level_number: int,
        at: datetime | None = None,
    ) -> dto.LevelTime:
        return await self.dao.level_time.set_to_level(
            team=team, game=game, level_number=level_number, at=at
        )

    async def commit(self) -> None:
        await self.dao.commit()


@dataclass
class GamePlayerDaoImpl(GamePlayerDao):
    dao: HolderDao

    async def lock_team_progress(self, team: dto.Team, game: dto.Game) -> None:
        await self.dao.level_time.lock_team_progress(team, game)

    async def lock_game_progress(self, game: dto.Game) -> None:
        await self.dao.level_time.lock_game_progress(game)

    async def check_waiver(self, player: dto.Player, team: dto.Team, game: dto.Game) -> bool:
        return await self.dao.waiver.check_waiver(player, team, game)

    async def is_team_finished(self, team: dto.Team, game: dto.FullGame) -> bool:
        level_time = await self.dao.level_time.get_current_level_time(team, game)
        return level_time.finished_at is not None

    async def get_played_teams(self, game: dto.Game) -> Iterable[dto.Team]:
        return await self.dao.waiver.get_played_teams(game)

    async def is_all_team_finished(self, game: dto.FullGame) -> bool:
        for team in await self.get_played_teams(game):
            if not await self.is_team_finished(team, game):
                return False
        return True

    async def is_key_duplicate(self, level: dto.LevelTime, team: dto.Team, key: str) -> bool:
        return await self.dao.key_time.is_duplicate(level, team, key)

    async def get_current_level(self, team: dto.Team, game: dto.Game) -> dto.Level:
        level_time = await self.dao.level_time.get_current_level_time(team=team, game=game)
        return await self.dao.level.get_by_number(
            game=game,
            level_number=level_time.level_number,
        )

    async def get_correct_typed_keys(
        self,
        level_time: dto.LevelTime,
        game: dto.Game,
        team: dto.Team,
    ) -> set[str]:
        return await self.dao.key_time.get_correct_typed_keys(level_time, game, team)

    async def get_game_wide(self, game: dto.Game) -> scn.GameWideScenario:
        return await self.dao.game.get_game_wide(game.id)

    async def get_typed_game_bonus_keys(self, game: dto.Game, team: dto.Team) -> set[str]:
        return await self.dao.key_time.get_typed_game_bonus_keys(game, team)

    async def save_key(
        self,
        key: str,
        team: dto.Team,
        level_time: dto.LevelTime,
        game: dto.Game,
        player: dto.Player,
        type_: enums.KeyType,
        is_duplicate: bool,
        event: dto.GameEvent | None = None,
        at: datetime | None = None,
    ) -> dto.KeyTime:
        return await self.dao.key_time.save_key(
            key=key,
            team=team,
            level_time=level_time,
            game=game,
            player=player,
            type_=type_,
            is_duplicate=is_duplicate,
            event=event,
        )

    async def get_team_typed_keys(
        self, game: dto.Game, team: dto.Team, level_time: dto.LevelTime
    ) -> list[dto.KeyTime]:
        return await self.dao.key_time.get_team_typed_keys(game, team, level_time)

    async def level_up(
        self,
        team: dto.Team,
        level_time: dto.LevelTime,
        game: dto.Game,
        next_level_number: int | None,
        at: datetime,
    ) -> None:
        await self.dao.level_time.set_finished(level_time, at=at)
        if next_level_number is not None:
            await self.dao.level_time.set_to_level(
                team=team,
                game=game,
                level_number=next_level_number,
                at=at,
            )

    async def finish(self, game: dto.Game) -> None:
        await self.dao.game.set_finished(game)

    async def get_current_level_time(self, team: dto.Team, game: dto.Game) -> dto.LevelTime:
        return await self.dao.level_time.get_current_level_time(team=team, game=game)

    async def get_orgs(
        self, game: dto.Game, with_deleted: bool = False
    ) -> list[dto.SecondaryOrganizer]:
        return await self.dao.organizer.get_orgs(game)

    async def get_next_level(self, level: dto.Level, game: dto.Game) -> dto.Level:
        assert level.number_in_game is not None
        return await self.dao.level.get_by_number(game=game, level_number=level.number_in_game + 1)

    async def get_level_by_name(self, level_name: str, game: dto.Game) -> dto.Level | None:
        return await self.dao.level.get_by_game_and_name_id(game, level_name)

    async def commit(self) -> None:
        await self.dao.commit()

    async def get_by_id(self, id_: int) -> dto.Team:
        return await self.dao.team.get_by_id(id_)

    async def get_level_time_by_id(
        self, id_: int, team: dto.Team, game: dto.Game
    ) -> dto.LevelTime:
        return await self.dao.level_time.get_by_id(id_, team, game)

    async def get_team_level_events(
        self, team: dto.Team, level_time: dto.LevelTime
    ) -> list[dto.GameEvent]:
        return await self.dao.events.get_team_level_events(team=team, level_time=level_time)

    async def save_event(
        self, team: dto.Team, game: dto.Game, level_time: dto.LevelTime, effects: action.Effects
    ) -> dto.GameEvent:
        return await self.dao.events.save_event(
            team=team, game=game, level_time=level_time, effects=effects
        )

    async def save_timer(self, level_time: dto.LevelTime, event: dto.GameEvent) -> dto.Timer:
        return await self.dao.timers.save_timer(level_time, event)
