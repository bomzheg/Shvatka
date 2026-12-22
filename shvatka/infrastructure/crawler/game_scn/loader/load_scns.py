import asyncio
import json
import logging
from collections.abc import Callable, Coroutine, Sequence
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, BinaryIO
from zipfile import Path as ZipPath

from adaptix import Retort
from dishka import make_async_container

from shvatka.common.config.parser.logging_config import setup_logging
from shvatka.common.config.parser.paths import common_get_paths
from shvatka.core.interfaces.clients.file_storage import FileGateway
from shvatka.core.interfaces.dal.game import GameUpserter
from shvatka.core.models import dto, enums
from shvatka.core.models.dto import scn  # noqa: F401
from shvatka.core.models.dto.export_stat import (
    GameStat,
    Key,
    Player,
    PlayerIdentity,
    TeamIdentity,
)
from shvatka.core.services.game import upsert_game
from shvatka.core.services.scenario.scn_zip import unpack_scn
from shvatka.core.utils import exceptions
from shvatka.core.utils.datetime_utils import add_timezone, tz_utc
from shvatka.infrastructure.db.dao import TeamDao
from shvatka.infrastructure.db.dao.holder import HolderDao
from shvatka.infrastructure.di import get_providers
from shvatka.tgbot.config.models.main import TgBotConfig

logger = logging.getLogger(__name__)


async def main():
    paths = common_get_paths("CRAWLER_PATH")

    setup_logging(paths)
    dishka = make_async_container(
        *get_providers("CRAWLER_PATH"),
    )
    try:
        config = await dishka.get(TgBotConfig)
        async with dishka() as request_dishka:
            dao = await request_dishka.get(HolderDao)
            game_upserter = await request_dishka.get(GameUpserter)
            file_gateway = await request_dishka.get(FileGateway)
            bot_player = await dao.player.upsert_author_dummy()
            await dao.commit()
            await load_scns(
                bot_player=bot_player,
                dao=dao,
                game_upserter=game_upserter,
                file_gateway=file_gateway,
                retort=await dishka.get(Retort),
                path=config.file_storage_config.path.parent / "scn",
            )
    finally:
        await dishka.close()


async def load_scns(
    bot_player: dto.Player,
    dao: HolderDao,
    game_upserter: GameUpserter,
    file_gateway: FileGateway,
    retort: Retort,
    path: Path,
):
    files = sorted(path.glob("*.zip"), key=lambda p: int(p.stem))
    for file in files:
        logger.info("loading game from file %s...", file.name)
        try:
            with file.open("rb") as game_zip_scn:
                game = await load_scn(
                    player=bot_player,
                    dao=game_upserter,
                    file_gateway=file_gateway,
                    retort=retort,
                    zip_scn=game_zip_scn,
                )
                if not game:
                    continue
                results = load_results(game_zip_scn, retort)
            await dao.game.set_completed(game)
            await set_results(game, results, dao)
            await dao.commit()

        except exceptions.CantEditGame:
            logger.info("game from file %s already loaded", file.name)
        else:
            logger.info("successfully loaded game %s with number %s", game.id, game.number)


def is_key_correct(team_keys: Sequence[Key], index: int) -> bool:
    if index == len(team_keys) - 1:
        # last key always close the game
        return True
    elif team_keys[index].level != team_keys[index + 1].level:  # noqa: SIM103
        # if level changed - key was correct
        return True
    else:
        # otherwise not correct
        return False


async def set_results(game: dto.FullGame, results: GameStat, dao: HolderDao):
    game_start_at = add_timezone(results.start_at, timezone=tz_utc)
    await dao.game.set_start_at(game, game_start_at)
    await dao.game.set_number(game, results.id)
    team_getter = get_team_getter(dao.team, results.team_identity)
    level_times = []
    for team_name, levels in results.results.items():
        team = await team_getter(team_name)
        previous: dto.LevelTime | None = None
        for level in levels:
            if level.at is None:
                continue
            at = add_timezone(level.at, timezone=tz_utc)
            if previous is not None:
                await dao.level_time.set_finished(previous, at=at)
                if level.number >= len(game.levels):
                    # the finish is not a level: its keys belong to the last one
                    level_times.append(previous)
                    continue
            previous = await dao.level_time.set_to_level(team, game, level.number, at)
            level_times.append(previous)
    for team_name, keys in results.keys.items():
        team = await team_getter(team_name)
        for i, key in enumerate(keys):  # type: int, dto.export_stat.Key
            player = await get_or_create_player(dao, key.player)
            await join_team_if_already_not(player, team, game_start_at, dao)
            await add_waiver_if_already_not(player, team, game, dao)
            await dao.key_time.save_key(
                key=key.value,
                team=team,
                game=game,
                player=player,
                level_time=level_times[key.level - 1],
                type_=enums.KeyType.simple if is_key_correct(keys, i) else enums.KeyType.wrong,
                is_duplicate=False,
                at=add_timezone(key.at, timezone=tz_utc),
            )


def get_team_getter(
    dao: TeamDao, team_identity: TeamIdentity
) -> Callable[[str], Coroutine[Any, Any, dto.Team]]:
    match team_identity:
        case TeamIdentity.bomzheg_engine_name:
            team_getter = dao.get_by_name
        case TeamIdentity.forum_name:
            team_getter = dao.get_by_forum_team_name
        case _:
            team_getter = dao.get_by_forum_team_name
    return team_getter


async def get_or_create_player(dao: HolderDao, player: Player):
    match player.identity:
        case PlayerIdentity.forum_name:
            result = await dao.player.get_by_forum_player_name(player.forum_name)
            if not result:
                result = await dao.player.create_for_forum_user_name(player.forum_name)
            return result
        case PlayerIdentity.tg_user_id:
            try:
                return await dao.player.get_by_user_id(player.tg_user_id)
            except exceptions.PlayerNotFoundError:
                return await dao.player.create_for_user(
                    await dao.user.upsert_user(dto.User(tg_id=player.tg_user_id))
                )
        case PlayerIdentity.username:
            result = await dao.player.get_by_username_or_none(player.username)
            if not result:
                result = await dao.player.create_dummy_with_username(player.username)
            return result


async def add_waiver_if_already_not(
    player: dto.Player, team: dto.Team, game: dto.Game, dao: HolderDao
):
    await dao.waiver.upsert_with_flush(
        dto.Waiver(
            player=player,
            team=team,
            game=game,
            played=enums.Played.yes,
        )
    )


async def join_team_if_already_not(
    player: dto.Player, team: dto.Team, at: datetime, dao: HolderDao
):
    current_team = await dao.team_player.get_team(player, for_date=at)
    if current_team is not None and current_team.id == team.id:
        return
    if current_team is not None:
        await dao.team_player.leave_team(player, at - timedelta(hours=8))
    await dao.team_player.join_team(
        player=player,
        team=team,
        role="Полевой",
        as_captain=False,
        joined_at=at - timedelta(hours=6),
    )


async def transfer_ownership(game: dto.FullGame, bot_player: dto.Player, dao: HolderDao):
    for guid in game.get_guids():
        await dao.file_info.transfer(guid, bot_player)
    for level in game.levels:
        await dao.level.transfer(level, bot_player)
    await dao.game.transfer(game, bot_player)


def load_results(game_zip_scn: BinaryIO, retort: Retort) -> GameStat:
    zip_path = ZipPath(game_zip_scn)
    for unpacked_file in zip_path.iterdir():
        if not unpacked_file.is_file():
            continue
        if unpacked_file.name != "results.json":
            continue
        with unpacked_file.open("r", encoding="utf8") as results_file:
            return retort.load(json.load(results_file), GameStat)
    raise ValueError("no results found")


async def load_scn(
    player: dto.Player,
    dao: GameUpserter,
    file_gateway: FileGateway,
    retort: Retort,
    zip_scn: BinaryIO,
) -> dto.FullGame | None:
    try:
        with unpack_scn(ZipPath(zip_scn)).open() as scenario:  # type: scn.RawGameScenario
            game = await upsert_game(scenario, player, dao, retort, file_gateway)
            await dao.commit()
    except exceptions.ScenarioNotCorrect as e:
        logger.exception("game scenario from player %s has problems", player.id, exc_info=e)
        return None
    logger.info("game scenario with id %s saved", game.id)
    return game


if __name__ == "__main__":
    asyncio.run(main())
