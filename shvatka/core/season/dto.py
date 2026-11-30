from __future__ import annotations

import enum
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from shvatka.core.models import dto
from shvatka.core.utils import exceptions


class SlotAuthorKind(enum.Enum):
    """Who is going to author the game on a taken date."""

    player = enum.auto()
    team = enum.auto()


class ScheduleStanding(enum.Enum):
    """Where a game stands in the season's plan once its start is planned.

    What `LinkedSlotSync` answers, and what the `GAME_PLANED` log line turns
    into «(вне расписания сезона)». Named rather than a bool because the call
    site is in another area entirely, where `True` says nothing.
    """

    in_schedule = enum.auto()
    """A date of the season holds this game."""

    out_of_schedule = enum.auto()
    """No date does — there never was one, or the game moved away from it."""


class ChangeType(enum.Enum):
    slot_added = enum.auto()
    slot_moved = enum.auto()
    slot_removed = enum.auto()
    slot_taken = enum.auto()
    slot_released = enum.auto()
    slot_orgs_changed = enum.auto()
    slot_note_changed = enum.auto()
    slot_game_linked = enum.auto()
    slot_game_unlinked = enum.auto()


@dataclass(frozen=True)
class LinkedGame:
    """The little a date needs to know about the game sitting in it."""

    id: int
    name: str
    start_at: datetime | None
    number: int | None


@dataclass(frozen=True)
class SlotDraft:
    """One date of a season being composed. Nothing of it is persisted yet."""

    slot_date: date
    note: str | None = None


@dataclass
class Slot:
    id: int
    season_id: int
    slot_date: date
    note: str | None = None
    owner: dto.Player | None = None
    author_kind: SlotAuthorKind | None = None
    team: dto.Team | None = None
    orgs: Sequence[dto.Player] = field(default_factory=list)
    game: LinkedGame | None = None
    taken_at: datetime | None = None

    @property
    def is_free(self) -> bool:
        return self.owner is None

    @property
    def is_linked(self) -> bool:
        return self.game is not None

    def is_mine(self, player: dto.Player | None) -> bool:
        return player is not None and self.owner is not None and self.owner.id == player.id

    @property
    def author_name(self) -> str | None:
        if self.author_kind == SlotAuthorKind.team and self.team is not None:
            return self.team.name
        if self.owner is not None:
            return self.owner.name_mention
        return None


@dataclass
class Season:
    id: int
    year: int
    published_by_id: int
    published_at: datetime
    updated_at: datetime
    slots: Sequence[Slot] = field(default_factory=list)
    log_chat_id: int | None = None
    log_message_id: int | None = None
    unpinned_at: datetime | None = None

    @property
    def is_announced(self) -> bool:
        return self.log_chat_id is not None and self.log_message_id is not None

    @property
    def last_date(self) -> date | None:
        return max((slot.slot_date for slot in self.slots), default=None)

    def get_slot(self, slot_id: int) -> Slot:
        """The date with that id, or `SlotNotFound` — an id from another season is a 404."""
        for slot in self.slots:
            if slot.id == slot_id:
                return slot
        raise exceptions.SlotNotFound(text=f"season {self.year} has no slot {slot_id}")

    def ensure_have_slot(self, slot_id: int) -> None:
        """`SlotNotFound` unless the date is this season's.

        For the callers that only need the id checked before they lock the row
        or read it back — they would otherwise discard a whole `get_slot`, and
        a discarded return value reads like a mistake.
        """
        self.get_slot(slot_id)


@dataclass
class ScheduleChange:
    id: int
    season_id: int
    type: ChangeType
    created_at: datetime
    slot_id: int | None = None
    actor_id: int | None = None
    payload: dict[str, Any] = field(default_factory=dict)
    published_at: datetime | None = None
