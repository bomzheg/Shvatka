from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Nomination:
    """A target that a branch pointed at when it closed, not opened yet (SHEP-0004)."""

    id: int
    level_number: int | None
    """None is the finish."""
    lane: int
    """The lane of the branch that nominated it."""
    nominated_at: datetime
