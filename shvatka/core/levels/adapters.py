from typing import Protocol

from shvatka.core.interfaces.dal.base import Committer
from shvatka.core.interfaces.dal.file_link import LevelFilesSyncDao
from shvatka.core.interfaces.dal.game import GameWideGetter
from shvatka.core.interfaces.dal.game_draft import ScenarioVersionBumper
from shvatka.core.interfaces.dal.level import (
    FreeLevelNameChecker,
    GameLevelsGetter,
    LevelByIdGetter,
    LevelCorrectUnlinker,
    LevelDeleter,
)
from shvatka.core.models import dto
from shvatka.core.models.dto import scn


class FreeLevelCreator(Committer, LevelFilesSyncDao, FreeLevelNameChecker, Protocol):
    async def create_free_level(
        self, author: dto.Player, scenario: scn.LevelScenario
    ) -> dto.Level:
        raise NotImplementedError


class LevelsGameGetter(GameLevelsGetter, GameWideGetter, Protocol):
    async def get_game_by_id(self, game_id: int) -> dto.Game:
        raise NotImplementedError


class LevelScenarioEditor(
    Committer,
    LevelFilesSyncDao,
    ScenarioVersionBumper,
    LevelByIdGetter,
    LevelsGameGetter,
    Protocol,
):
    async def update_scenario(self, level: dto.Level, scenario: scn.LevelScenario) -> dto.Level:
        raise NotImplementedError


class GameLevelUnlinker(LevelCorrectUnlinker, LevelsGameGetter, Protocol):
    pass


class GameLevelDeleter(LevelDeleter, LevelsGameGetter, Protocol):
    pass
