import pytest

from shvatka.core.models import dto
from shvatka.core.services.level import delete_level, unlink_level
from shvatka.core.utils import exceptions
from shvatka.infrastructure.db.dao.complex.game import (
    LevelCorrectUnlinkerImpl,
    LevelDeleterImpl,
)
from shvatka.infrastructure.db.dao.holder import HolderDao


@pytest.mark.asyncio
async def test_unlinking_a_next_level_is_refused(
    routed_game: dto.FullGame, author: dto.Player, dao: HolderDao, check_dao: HolderDao
):
    level = routed_game.levels[1]

    with pytest.raises(exceptions.GameError) as error:
        await unlink_level(level, author, LevelCorrectUnlinkerImpl(dao))
    assert level.name_id in error.value.notify_user
    assert (await check_dao.level.get_by_id(level.db_id)).game_id == routed_game.id


@pytest.mark.asyncio
async def test_deleting_a_next_level_is_refused(
    routed_game: dto.FullGame, author: dto.Player, dao: HolderDao, check_dao: HolderDao
):
    level = routed_game.levels[1]

    with pytest.raises(exceptions.GameError):
        await delete_level(level, author, LevelDeleterImpl(dao))
    assert (await check_dao.level.get_by_id(level.db_id)).game_id == routed_game.id


@pytest.mark.asyncio
async def test_unlinking_a_level_nobody_routes_to(
    game: dto.FullGame, author: dto.Player, dao: HolderDao, check_dao: HolderDao
):
    level = game.levels[-1]

    await unlink_level(level, author, LevelCorrectUnlinkerImpl(dao))

    assert (await check_dao.level.get_by_id(level.db_id)).game_id is None


@pytest.mark.asyncio
async def test_deleting_a_level_nobody_routes_to(
    game: dto.FullGame, author: dto.Player, dao: HolderDao, check_dao: HolderDao
):
    level = game.levels[-1]

    await delete_level(level, author, LevelDeleterImpl(dao))

    assert level.db_id not in {
        game_level.db_id for game_level in await check_dao.level.get_game_levels(game)
    }
