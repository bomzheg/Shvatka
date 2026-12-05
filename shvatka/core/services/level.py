from collections.abc import Sequence

from shvatka.core.interfaces.dal.level import (
    GameLevelsWriter,
    LevelByIdGetter,
    LevelCorrectUnlinker,
    LevelDeleter,
    MyLevelsGetter,
)
from shvatka.core.models import dto
from shvatka.core.models.dto import scn
from shvatka.core.rules.level import check_can_edit, check_is_author, check_is_org
from shvatka.core.services.scenario.files import sync_files_for_level


async def save_game_levels(
    author: dto.Player,
    game: dto.Game,
    levels: Sequence[scn.LevelScenario],
    dao: GameLevelsWriter,
    changes: scn.ScenarioChanges | None = None,
) -> list[dto.GamedLevel]:
    """Make `levels` the levels of `game`, matched to its current ones by name_id (SHEP-0017).

    A level that keeps its name, or is renamed in `changes`, keeps its row; a level the
    scenario drops becomes free. Free levels and other games' levels are never adopted,
    whatever their names.
    """
    current = {level.name_id: level for level in await dao.get_game_levels(game)}
    matched = scn.match_saved_levels(
        saved_levels=current,
        new_level_ids=[level.id for level in levels],
        changes=changes or scn.ScenarioChanges(),
    )
    await dao.unlink_all(game)
    saved_levels = []
    for number, (level, existing) in enumerate(zip(levels, matched, strict=True)):
        if existing is not None:
            saved = await dao.update_gamed(existing, level, game, number)
        else:
            saved = await dao.create_gamed(author, level, game, number)
        await sync_files_for_level(saved, dao)
        saved_levels.append(saved)
    return saved_levels


async def unlink_level(level: dto.Level, author: dto.Player, dao: LevelCorrectUnlinker):
    check_can_edit(level, author)
    game_id = level.game_id
    await dao.unlink(level)
    if game_id:
        await dao.update_number_in_game(game_id)
        await dao.bump_scenario_version(game_id)
    await dao.commit()


async def get_all_my_free_levels(author: dto.Player, dao: MyLevelsGetter) -> list[dto.Level]:
    return list(filter(lambda level: level.game_id is None, await dao.get_all_my(author)))


async def get_by_id(id_: int, author: dto.Player, dao: LevelByIdGetter) -> dto.Level:
    level = await dao.get_by_id(id_)
    check_is_author(level, author)
    return level


async def delete_level(level: dto.Level, author: dto.Player, dao: LevelDeleter) -> None:
    check_can_edit(level, author)
    # there is no ON DELETE CASCADE; drop the level's file links explicitly first.
    await dao.delete_level_files(level.db_id)
    await dao.delete(level.db_id)
    if level.game_id is not None:
        await dao.bump_scenario_version(level.game_id)
    await dao.commit()


async def get_level_by_id_for_org(
    id_: int, org: dto.SecondaryOrganizer, dao: LevelByIdGetter
) -> dto.Level:
    level = await dao.get_by_id(id_=id_)
    check_is_org(level, org)
    return level
