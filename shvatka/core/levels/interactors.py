from dataclasses import dataclass

from shvatka.core.interfaces.identity import IdentityProvider
from shvatka.core.levels.adapters import FreeLevelCreator, LevelScenarioEditor
from shvatka.core.models import dto
from shvatka.core.models.dto import scn
from shvatka.core.players.player import check_allow_be_author
from shvatka.core.rules.game import check_game_editable, check_game_scenario
from shvatka.core.rules.level import check_is_author
from shvatka.core.services.scenario.files import sync_files_for_level
from shvatka.core.utils.exceptions import LevelError, LevelNameTaken


@dataclass(kw_only=True, slots=True, frozen=True)
class CreateLevelInteractor:
    dao: FreeLevelCreator

    async def __call__(self, scenario: scn.LevelScenario, identity: IdentityProvider) -> dto.Level:
        author = await identity.get_required_player()
        check_allow_be_author(author)
        if await self.dao.is_free_name_id_exist(author, scenario.id):
            raise LevelNameTaken(
                player=author,
                notify_user=f"У тебя уже есть уровень {scenario.id} без игры",
            )
        level = await self.dao.create_free_level(author, scenario)
        await sync_files_for_level(level, self.dao)
        await self.dao.commit()
        return level


@dataclass(kw_only=True, slots=True, frozen=True)
class EditLevelInteractor:
    dao: LevelScenarioEditor

    async def __call__(
        self, level_id: int, scenario: scn.LevelScenario, identity: IdentityProvider
    ) -> dto.Level:
        author = await identity.get_required_player()
        check_allow_be_author(author)
        level = await self.dao.get_by_id(level_id)
        check_is_author(level, author)
        if scenario.id != level.name_id:
            raise LevelError(
                level_id=level.db_id,
                player=author,
                text=f"level {level.db_id} can't be renamed to {scenario.id} here",
                notify_user="id уровня нельзя изменить при редактировании",
            )
        if level.game_id is not None:
            game = await self.dao.get_game_by_id(level.game_id)
            check_game_editable(game)
            # the game is checked as a whole, with the edited level in it
            check_game_scenario(
                game,
                [
                    scenario if game_level.db_id == level.db_id else game_level.scenario
                    for game_level in await self.dao.get_game_levels(game)
                ],
                await self.dao.get_game_wide(game.id),
            )
        saved = await self.dao.update_scenario(level, scenario)
        await sync_files_for_level(saved, self.dao)
        if saved.game_id is not None:
            await self.dao.bump_scenario_version(saved.game_id)
        await self.dao.commit()
        return saved
