from copy import deepcopy

import pytest
from adaptix import Retort

from shvatka.core.interfaces.clients.file_storage import FileGateway
from shvatka.core.levels.interactors import CreateLevelInteractor, EditLevelInteractor
from shvatka.core.models import dto
from shvatka.core.models.dto.scn.game import RawGameScenario
from shvatka.core.models.dto.scn.level import LevelScenario
from shvatka.core.services.game import add_level, upsert_game
from shvatka.core.services.scenario.level_ops import load_level
from shvatka.core.utils.exceptions import CantEditGame, LevelNameTaken
from shvatka.infrastructure.db.dao.complex.game import (
    FreeLevelCreatorImpl,
    GameCreatorImpl,
    GameUpserterImpl,
    LevelScenarioEditorImpl,
)
from shvatka.infrastructure.db.dao.holder import HolderDao
from tests.fixtures.identity import MockIdentityProvider


async def create_free_level(scn: LevelScenario, author: dto.Player, dao: HolderDao) -> dto.Level:
    interactor = CreateLevelInteractor(dao=FreeLevelCreatorImpl(dao))
    return await interactor(scn, MockIdentityProvider(player=author))


def renamed_game(raw: RawGameScenario, name: str) -> RawGameScenario:
    scn = deepcopy(raw.scn)
    scn["name"] = name
    return RawGameScenario(scn=scn, files=raw.files)


@pytest.mark.asyncio
async def test_simple_level(
    simple_scn: RawGameScenario, author: dto.Player, dao: HolderDao, retort: Retort
):
    lvl = await create_free_level(load_level(simple_scn.scn["levels"][0], retort), author, dao)

    assert lvl.db_id is not None
    assert await dao.level.count() == 1

    assert isinstance(lvl.scenario, LevelScenario)
    assert lvl.scenario.id == lvl.name_id
    assert lvl.author == author
    assert lvl.game_id is None
    assert lvl.number_in_game is None

    assert lvl.scenario.get_keys() == {"SH123", "SH321"}


@pytest.mark.asyncio
async def test_second_free_level_with_same_name_refused(
    simple_scn: RawGameScenario, author: dto.Player, dao: HolderDao, retort: Retort
):
    scn = load_level(simple_scn.scn["levels"][0], retort)
    await create_free_level(scn, author, dao)
    with pytest.raises(LevelNameTaken):
        await create_free_level(scn, author, dao)
    assert await dao.level.count() == 1


@pytest.mark.asyncio
async def test_free_level_may_reuse_name_of_game_level(
    simple_scn: RawGameScenario,
    author: dto.Player,
    dao: HolderDao,
    retort: Retort,
    file_gateway: FileGateway,
):
    game = await upsert_game(simple_scn, author, GameUpserterImpl(dao), retort, file_gateway)
    await dao.commit()
    free = await create_free_level(load_level(simple_scn.scn["levels"][0], retort), author, dao)

    assert free.name_id == game.levels[0].name_id
    assert free.db_id != game.levels[0].db_id
    assert free.game_id is None


@pytest.mark.asyncio
async def test_two_games_reuse_level_names(
    simple_scn: RawGameScenario,
    author: dto.Player,
    dao: HolderDao,
    check_dao: HolderDao,
    retort: Retort,
    file_gateway: FileGateway,
):
    first = await upsert_game(simple_scn, author, GameUpserterImpl(dao), retort, file_gateway)
    await dao.commit()
    second = await upsert_game(
        renamed_game(simple_scn, "Another game"),
        author,
        GameUpserterImpl(dao),
        retort,
        file_gateway,
    )
    await dao.commit()

    assert first.id != second.id
    assert [lvl.name_id for lvl in first.levels] == [lvl.name_id for lvl in second.levels]
    assert {lvl.db_id for lvl in first.levels}.isdisjoint({lvl.db_id for lvl in second.levels})
    assert await check_dao.level.count() == 4

    first_level = await check_dao.level.get_by_game_and_name_id(first, "first")
    second_level = await check_dao.level.get_by_game_and_name_id(second, "first")
    assert first_level is not None
    assert second_level is not None
    assert first_level.game_id == first.id
    assert second_level.game_id == second.id
    assert await check_dao.level.get_by_game_and_name_id(first, "missing") is None


@pytest.mark.asyncio
async def test_reupload_keeps_rows_and_does_not_adopt_free_level(
    simple_scn: RawGameScenario,
    author: dto.Player,
    dao: HolderDao,
    check_dao: HolderDao,
    retort: Retort,
    file_gateway: FileGateway,
):
    game = await upsert_game(simple_scn, author, GameUpserterImpl(dao), retort, file_gateway)
    await dao.commit()
    first_ids = [lvl.db_id for lvl in game.levels]

    # drop "second": it becomes free; a re-upload with it back must not adopt that free row
    only_first = deepcopy(simple_scn.scn)
    only_first["levels"] = only_first["levels"][:1]
    game = await upsert_game(
        RawGameScenario(scn=only_first, files=simple_scn.files),
        author,
        GameUpserterImpl(dao),
        retort,
        file_gateway,
    )
    await dao.commit()
    assert [lvl.db_id for lvl in game.levels] == first_ids[:1]
    dropped = await check_dao.level.get_by_id(first_ids[1])
    assert dropped.game_id is None

    game = await upsert_game(simple_scn, author, GameUpserterImpl(dao), retort, file_gateway)
    await dao.commit()
    assert game.levels[0].db_id == first_ids[0]
    assert game.levels[1].db_id != first_ids[1]
    assert (await check_dao.level.get_by_id(first_ids[1])).game_id is None
    assert await check_dao.level.count() == 3


@pytest.mark.asyncio
async def test_add_level_refuses_name_taken_in_game(
    simple_scn: RawGameScenario,
    author: dto.Player,
    dao: HolderDao,
    retort: Retort,
    file_gateway: FileGateway,
):
    game = await upsert_game(simple_scn, author, GameUpserterImpl(dao), retort, file_gateway)
    await dao.commit()
    free = await create_free_level(load_level(simple_scn.scn["levels"][0], retort), author, dao)

    with pytest.raises(LevelNameTaken):
        await add_level(game, free, author, GameCreatorImpl(dao))


@pytest.mark.asyncio
async def test_edit_level_updates_the_row(
    simple_scn: RawGameScenario,
    author: dto.Player,
    dao: HolderDao,
    check_dao: HolderDao,
    retort: Retort,
):
    level = await create_free_level(load_level(simple_scn.scn["levels"][0], retort), author, dao)
    new_scn = load_level(simple_scn.scn["levels"][1], retort)
    new_scn.id = level.name_id

    interactor = EditLevelInteractor(dao=LevelScenarioEditorImpl(dao))
    await interactor(level.db_id, new_scn, MockIdentityProvider(player=author))

    saved = await check_dao.level.get_by_id(level.db_id)
    assert saved.scenario.get_keys() == new_scn.get_keys()
    assert await check_dao.level.count() == 1


@pytest.mark.asyncio
async def test_cant_edit_level_of_finished_game(finished_game: dto.FullGame, dao: HolderDao):
    level = finished_game.levels[0]
    interactor = EditLevelInteractor(dao=LevelScenarioEditorImpl(dao))
    with pytest.raises(CantEditGame):
        await interactor(
            level.db_id, level.scenario, MockIdentityProvider(player=finished_game.author)
        )
