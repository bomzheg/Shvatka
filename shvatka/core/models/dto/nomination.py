from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Nomination:
    """A target that a branch pointed at when it closed, not opened yet (SHEP-0004)."""

    id: int
    level_number: int | None
    """None is the finish of the game: a branch that ends on its own points there,
    and the team gets there once no other branch is left."""
    level_time_id: int
    """The branch that nominated it."""
    lane: int
    """The lane of that branch."""
    nominated_at: datetime
