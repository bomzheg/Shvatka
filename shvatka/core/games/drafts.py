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


def check_draft_payload(payload: object) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise GameDraftNotCorrect(text="draft payload must be a json object")
    if not isinstance(payload.get("name"), str):
        raise GameDraftNotCorrect(text="draft payload must have a string name")
    if not isinstance(payload.get("levels"), list):
        raise GameDraftNotCorrect(text="draft payload must have a list of levels")
    return payload


def check_draft_version(version: int) -> None:
    if version < 0:
        raise GameDraftNotCorrect(text=f"draft version can't be negative, got {version}")
