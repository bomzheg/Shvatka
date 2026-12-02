from typing import Protocol

from shvatka.core.interfaces.dal.base import Committer
from shvatka.core.interfaces.dal.file_link import LevelFilesDeleter, LevelFilesSyncDao
from shvatka.core.interfaces.dal.game_draft import ScenarioVersionBumper
from shvatka.core.models import dto
from shvatka.core.models.dto import scn


class LevelUpserter(Committer, LevelFilesSyncDao, ScenarioVersionBumper, Protocol):
    async def upsert_gamed(
        self,
        author: dto.Player,
        scenario: scn.LevelScenario,
        game: dto.Game,
        no_in_game: int,
    ) -> dto.GamedLevel:
        raise NotImplementedError

    async def upsert(
        self,
        author: dto.Player,
        scenario: scn.LevelScenario,
    ) -> dto.Level:
        raise NotImplementedError

    async def unlink_all(self, game: dto.Game) -> None:
        raise NotImplementedError


class LevelByGameAndNumberGetter(Protocol):
    async def get_level_by_game_and_number(self, game: dto.Game, number: int) -> dto.GamedLevel:
        raise NotImplementedError


class MyLevelsGetter(Protocol):
    async def get_all_my(self, author: dto.Player) -> list[dto.Level]:
        raise NotImplementedError


class LevelByIdGetter(Protocol):
    async def get_by_id(self, id_: int) -> dto.Level:
        raise NotImplementedError


class LevelLinker(Committer, LevelFilesSyncDao, ScenarioVersionBumper, Protocol):
    async def link_to_game(self, level: dto.Level, game: dto.Game) -> dto.GamedLevel:
        raise NotImplementedError


class LevelAuthorMerger(Protocol):
    async def replace_levels_author(self, primary: dto.Player, secondary: dto.Player) -> None:
        raise NotImplementedError


class LevelUnlinker(Protocol):
    async def unlink(self, level: dto.Level) -> None:
        raise NotImplementedError


class LevelReorder(Protocol):
    async def update_number_in_game(self, game_id: int) -> None:
        raise NotImplementedError


class LevelDeleter(Committer, LevelFilesDeleter, ScenarioVersionBumper, Protocol):
    async def delete(self, level_id: int) -> None:
        raise NotImplementedError


class LevelCorrectUnlinker(
    Committer, LevelUnlinker, LevelReorder, ScenarioVersionBumper, Protocol
):
    pass


class MaxLevelNumberGetter(Protocol):
    async def get_max_level_number(self, game: dto.Game) -> int:
        raise NotImplementedError
