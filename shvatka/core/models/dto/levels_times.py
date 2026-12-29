from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime

from .game import Game
from .team import Team


@dataclass
class LevelTime:
    id: int
    game: Game
    team: Team
    level_number: int
    start_at: datetime
    finished_at: datetime | None = field(default=None, kw_only=True)
    """When the team left the level; None while it is still on it. A team whose latest
    level is left has finished the game."""
    lane: int = field(default=0, kw_only=True)
    """The column the branch is shown in, the same for the whole team (SHEP-0004)."""

    def to_on_game(
        self,
        hint: SpyHintInfo | None,
        name_id: str | None = None,
    ) -> LevelTimeOnGame:
        return LevelTimeOnGame(
            id=self.id,
            game=self.game,
            team=self.team,
            level_number=self.level_number,
            start_at=self.start_at,
            finished_at=self.finished_at,
            hint=hint,
            name_id=name_id,
        )

    def __repr__(self) -> str:
        return (
            f"<LevelTime team={self.team} level_number={self.level_number} "
            f"at={self.start_at.isoformat()}>"
        )


@dataclass(frozen=True)
class Position:
    """Everything a team is on at the moment: its open branches."""

    branches: list[LevelTime]
    """In the order the team reached them."""

    def __post_init__(self) -> None:
        if closed := [branch.id for branch in self.branches if branch.finished_at is not None]:
            raise ValueError(f"level times {closed} are already left, they are not open branches")

    @classmethod
    def from_level_times(cls, level_times: Iterable[LevelTime]) -> Position:
        return cls([lt for lt in level_times if lt.finished_at is None])

    @property
    def is_finished(self) -> bool:
        return not self.branches

    @property
    def is_parallel(self) -> bool:
        return len(self.branches) > 1

    def get_branch(self, level_time_id: int) -> LevelTime | None:
        """None if the team has left that level."""
        for branch in self.branches:
            if branch.id == level_time_id:
                return branch
        return None

    def opened_since(self, previous: Position) -> list[LevelTime]:
        return [b for b in self.branches if previous.get_branch(b.id) is None]

    def left_since(self, previous: Position) -> list[LevelTime]:
        return previous.opened_since(self)


def get_finish_time(level_times: Iterable[LevelTime]) -> datetime | None:
    """When a team with these level times finished the game; None if it never did."""
    result = None
    for level_time in level_times:
        if level_time.finished_at is None:
            return None
        if result is None or level_time.finished_at > result:
            result = level_time.finished_at
    return result


@dataclass
class SpyHintInfo:
    number: int
    time: int
    """minutes"""


@dataclass
class LevelTimeOnGame(LevelTime):
    hint: SpyHintInfo | None
    name_id: str | None
    """None when the game no longer has the level."""

    def __repr__(self) -> str:
        return super().__repr__()


@dataclass
class GameStat:
    level_times: dict[Team, list[LevelTime]]


@dataclass
class GameStatWithHints:
    level_times: dict[Team, list[LevelTimeOnGame]]
