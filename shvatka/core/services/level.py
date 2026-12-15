from collections.abc import Sequence

from shvatka.core.interfaces.dal.level import (
    GameLevelsWriter,
    LevelByIdGetter,
    MyLevelsGetter,
)
from shvatka.core.levels.adapters import GameLevelDeleter, GameLevelUnlinker, LevelsGameGetter
from shvatka.core.models import dto
from shvatka.core.models.dto import scn
from shvatka.core.rules.game import check_game_scenario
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


async def check_game_without(level: dto.Level, dao: LevelsGameGetter) -> None:
    # a level leaving its game mustn't break it, e.g. by being another level's next_level
    if level.game_id is None:
        return
    game = await dao.get_game_by_id(level.game_id)
    check_game_scenario(
        game,
        [
            game_level.scenario
            for game_level in await dao.get_game_levels(game)
            if game_level.db_id != level.db_id
        ],
        await dao.get_game_wide(game.id),
    )


async def unlink_level(level: dto.Level, author: dto.Player, dao: GameLevelUnlinker):
    check_can_edit(level, author)
    await check_game_without(level, dao)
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


async def delete_level(level: dto.Level, author: dto.Player, dao: GameLevelDeleter) -> None:
    check_can_edit(level, author)
    await check_game_without(level, dao)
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
