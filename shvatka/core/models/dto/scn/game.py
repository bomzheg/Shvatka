from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import BinaryIO, Literal

from shvatka.core.models import enums
from shvatka.core.models.dto import action, hints
from shvatka.core.models.dto.export_stat import GameStat
from shvatka.core.utils import exceptions

from .game_conditions import GameConditions, GameWideScenario
from .level import LevelScenario, check_all_files_in_hints_saved
from .level import check_all_files_saved as check_all_in_level_saved

GAME_WIDE_KEY = "game_wide"


@dataclass
class GameScenario:
    name: str
    levels: list[LevelScenario]
    __model_version__: Literal[1]
    game_wide: GameWideScenario = field(default_factory=GameWideScenario, kw_only=True)

    def __post_init__(self) -> None:
        levels_ids = {level.id for level in self.levels}
        if len(levels_ids) != len(self.levels):
            counts = Counter(level.id for level in self.levels)
            duplicates = [id_ for id_, count in counts.items() if count > 1]
            raise exceptions.GameError(
                f"Level ids must be unique in a game, but {duplicates} are repeated"
            )
        for level in self.levels:
            for effect in level.get_effects():
                if not effect.is_routed_level_up():
                    continue
                if effect.next_level not in levels_ids:
                    raise exceptions.GameError(
                        f"Level {level.id} contains condition "
                        f"with next level {effect.next_level}, "
                        f"but there is not any level with such id. "
                        f"Existed levels is {levels_ids}"
                    )
        check_no_keys_overlap(self.levels, self.game_wide.conditions)


@dataclass
class FullGameScenario(GameScenario):
    files: Sequence[hints.FileMeta]

    def __post_init__(self) -> None:
        super().__post_init__()
        check_all_files_saved(self, {f.guid for f in self.files})


@dataclass
class UploadedGameScenario(GameScenario):
    files: list[hints.UploadedFileMeta]

    def __post_init__(self) -> None:
        super().__post_init__()
        check_all_files_saved(self, {f.guid for f in self.files})


@dataclass
class ParsedGameScenario(GameScenario):
    files: list[hints.FileMetaLightweight]

    def __post_init__(self) -> None:
        super().__post_init__()
        check_all_files_saved(self, {f.guid for f in self.files})


@dataclass
class ParsedCompletedGameScenario(ParsedGameScenario):
    id: int
    start_at: datetime
    files_contents: dict[str, BinaryIO]
    stat: GameStat
    status: enums.GameStatus = enums.GameStatus.complete


@dataclass
class RawGameScenario:
    scn: dict
    files: dict[str, BinaryIO]
    stat: dict | None = None


def check_all_files_saved(game: GameScenario, guids: set[str]):
    for level in game.levels:
        check_all_in_level_saved(level, guids)
    check_all_files_in_hints_saved(game.game_wide.conditions.get_hints(), guids)


def get_level_keys(level: LevelScenario) -> set[action.SHKey]:
    return {
        key
        for condition in level.conditions
        if isinstance(condition, action.KeyCondition)
        for key in condition.get_keys()
    }


def check_no_keys_overlap(
    levels: Sequence[LevelScenario], game_conditions: GameConditions
) -> None:
    # a key the level knows is always the level's, so a game-wide copy of it would
    # silently never work: an author gets an error instead (SHEP-0020)
    game_keys = game_conditions.get_keys()
    if not game_keys:
        return
    for level in levels:
        if overlap := game_keys.intersection(get_level_keys(level)):
            raise exceptions.GameConditionsError(
                text=f"level {level.id} has keys which are game-wide keys too",
                notify_user=f"Уровень {level.id} содержит ключи, которые уже есть "
                "среди бонусных ключей игры",
                confidential=f"{overlap}",
            )
