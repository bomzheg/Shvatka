from dataclasses import dataclass
from datetime import datetime
from typing import Any

from shvatka.core.models import dto
from shvatka.core.utils.exceptions import GameDraftNotCorrect

DRAFT_MAX_BYTES = 1024 * 1024


@dataclass(kw_only=True, frozen=True, slots=True)
class GameDraft:
    game_id: int
    payload: dict[str, Any]
    version: int
    base_scenario_version: int
    updated_at: datetime
    updated_by_id: int


@dataclass(kw_only=True, frozen=True, slots=True)
class GameDraftState:
    scenario_version: int
    draft: GameDraft | None

    @property
    def is_stale(self) -> bool:
        return self.draft is not None and self.draft.base_scenario_version != (
            self.scenario_version
        )


@dataclass(kw_only=True, frozen=True, slots=True)
class MyGame:
    game: dto.Game
    draft_updated_at: datetime | None


@dataclass(kw_only=True, frozen=True, slots=True)
class DraftWrite:
    payload: dict[str, Any]
    version: int
    base_scenario_version: int

    def __post_init__(self) -> None:
        if self.version < 0:
            raise GameDraftNotCorrect(text=f"draft version can't be negative, got {self.version}")
        if not isinstance(self.payload, dict):
            raise GameDraftNotCorrect(text="draft payload must be a json object")
        if not isinstance(self.payload.get("name"), str):
            raise GameDraftNotCorrect(text="draft payload must have a string name")
        if not isinstance(self.payload.get("levels"), list):
            raise GameDraftNotCorrect(text="draft payload must have a list of levels")
