import enum
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from shvatka.core.models import dto, enums
from shvatka.core.models.dto import action, hints


@dataclass(kw_only=True, frozen=True, slots=True)
class Event:
    id: int
    level_time_id: int
    at: datetime
    effects: action.Effects
    key: action.SHKey | None = None
    is_timer: bool


class BonusSource(enum.StrEnum):
    key = enum.auto()
    game_key = enum.auto()
    """a bonus key of the whole game (SHEP-0020): tied to no level"""
    timer = enum.auto()
    unknown = enum.auto()


@dataclass(kw_only=True, frozen=True, slots=True)
class BonusEvent:
    at: datetime
    effects: action.Effects
    source: BonusSource
    key: action.SHKey | None
    level_time_id: int | None
    level_number: int | None = None

    def with_level_number(self, level_number: int | None) -> "BonusEvent":
        return BonusEvent(
            at=self.at,
            effects=self.effects,
            source=self.source,
            key=self.key,
            level_time_id=self.level_time_id,
            level_number=level_number,
        )

    @property
    def is_game_wide(self) -> bool:
        return self.source == BonusSource.game_key

    @property
    def minutes(self) -> float:
        return self.effects.bonus_minutes

    @property
    def td(self) -> timedelta:
        return timedelta(minutes=self.minutes)


@dataclass(kw_only=True, frozen=True, slots=True)
class GameStatWithBonuses:
    level_times: dict[dto.Team, list[dto.LevelTimeOnGame]]
    bonuses: dict[int, list[BonusEvent]]
    """{team_id: [...]} — only teams that actually have bonuses."""


@dataclass(kw_only=True, frozen=True, slots=True)
class BranchHints:
    level_number: int
    level_time_id: int
    lane: int
    started_at: datetime
    hints: list[hints.TimeHint]
    is_last_hint_shown: bool
    """Whether the last of ``hints`` is the last time hint the level has."""

    def get_guids(self) -> list[str]:
        return [g for h in self.hints for g in h.get_guids()]


@dataclass(kw_only=True, frozen=True, slots=True)
class CurrentHintsAndKeys:
    game_id: int
    branches: list[BranchHints]
    """The levels the team has open, ordered by lane."""
    is_finished: bool
    typed_keys: list[dto.InsertedKey]
    events: list[Event]
    level_numbers_by_name_id: dict[str, int]
    """Mapping of level name_id to its number_in_game, used to resolve effects' next_level."""


@dataclass(kw_only=True, frozen=True, slots=True)
class CurrentHintsOnly:
    game_id: int
    branches: list[BranchHints]

    @property
    def is_finished(self) -> bool:
        return not self.branches

    def get_guids(self) -> list[str]:
        return [g for branch in self.branches for g in branch.get_guids()]


@dataclass(kw_only=True, frozen=True, slots=True)
class PassedLevelHints:
    level_number: int
    level_time_id: int
    started_at: datetime
    finished_at: datetime
    hints: list[hints.TimeHint]
    is_last_hint_shown: bool
    """Whether the last of ``hints`` is the last time hint the level has."""

    @property
    def duration(self) -> timedelta:
        return self.finished_at - self.started_at

    def get_guids(self) -> list[str]:
        return [g for h in self.hints for g in h.get_guids()]


@dataclass(kw_only=True, frozen=True, slots=True)
class PassedLevels:
    game_id: int
    levels: list[PassedLevelHints]

    def get_guids(self) -> list[str]:
        return [g for level in self.levels for g in level.get_guids()]


@dataclass(kw_only=True, frozen=True, slots=True)
class FoundBonusHints:
    bonus_hints: dict[UUID, list[hints.AnyHint]]
    """{effect_id: []}"""


@dataclass(kw_only=True, frozen=True, slots=True)
class MyRole:
    waiver_vote: enums.Played | None
    team: dto.Team | None
    org: dto.Organizer | None
