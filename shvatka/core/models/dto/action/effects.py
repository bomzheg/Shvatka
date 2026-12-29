from collections.abc import Sequence
from dataclasses import dataclass, field
from uuid import UUID

from shvatka.core.models.dto import hints


@dataclass(kw_only=True)
class Effects:
    id: UUID
    hints_: Sequence[hints.AnyHint] = field(default_factory=tuple)
    bonus_minutes: float = 0.0
    level_up: bool = False
    """The team leaves the level."""
    next_level: list[str] | None = None
    """name_id of the levels to open: None is the next one in order, an empty one is the finish.
    Without level_up they open while the team stays on the level."""

    def is_no_effects(self) -> bool:
        return not any((self.next_level, self.level_up, self.bonus_minutes, self.hints_))

    def is_bonus_only(self) -> bool:
        return (
            self.bonus_minutes != 0.0
            and not self.hints_
            and not self.level_up
            and not self.next_level
        )

    def moves_team(self) -> bool:
        return self.level_up or bool(self.next_level)

    def is_routed_level_up(self) -> bool:
        return self.level_up and self.next_level is not None

    def get_guids(self) -> list[str]:
        return [g for h in self.hints_ for g in h.get_guids()]
