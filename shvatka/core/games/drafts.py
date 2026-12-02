"""Scenario drafts: the constructor form as the author typed it (SHEP-0016).

A draft is never validated as a scenario — the levels tables are the scenario.
All a draft has to be is JSON shaped roughly like one.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from shvatka.core.models import dto
from shvatka.core.utils.exceptions import GameDraftNotCorrect

DRAFT_MAX_BYTES = 1024 * 1024
"""The largest draft request body the edges accept."""


@dataclass(kw_only=True, frozen=True, slots=True)
class GameDraft:
    game_id: int
    payload: dict[str, Any]
    version: int
    """Optimistic lock: +1 on every write, starting from 1."""
    base_scenario_version: int
    """The game's scenario version the edits started from."""
    updated_at: datetime
    updated_by_id: int


@dataclass(kw_only=True, frozen=True, slots=True)
class GameDraftState:
    scenario_version: int
    """The game's scenario version now — what a new draft should start from."""
    draft: GameDraft | None

    @property
    def is_stale(self) -> bool:
        """The scenario was written elsewhere since the draft was started."""
        return self.draft is not None and self.draft.base_scenario_version != (
            self.scenario_version
        )


@dataclass(kw_only=True, frozen=True, slots=True)
class MyGame:
    game: dto.Game
    draft_updated_at: datetime | None


def check_draft_payload(payload: object) -> dict[str, Any]:
    """Only the loose shape: an object with a string `name` and a list `levels`.

    What is inside the levels is not looked at — that is what makes it a draft.
    """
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
