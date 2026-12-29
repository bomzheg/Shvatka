"""Which nominated levels open now, and which ones still wait (SHEP-0004)."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from shvatka.core.games.routing import RoutingGraph
from shvatka.core.models import dto

logger = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=True)
class Opening:
    level_number: int | None
    """None is the finish of the game: there is nothing to open."""
    nominations: Sequence[dto.Nomination]
    lane: int
    branch: dto.LevelTime | None = None
    """Set when the team is on that level already, so the branches just merge."""


class OpeningPlanner:
    def __init__(
        self, graph: RoutingGraph, position: dto.Position, pending: Sequence[dto.Nomination]
    ) -> None:
        self.graph = graph
        self.open = {branch.level_number: branch for branch in position.branches}
        """Levels the team is on now."""
        self.finish = [n for n in pending if n.level_number is None]
        """Branches that ended with the finish of the game."""
        self.merging: dict[int, list[dto.Nomination]] = {}
        """Nominated levels the team is on already: nothing opens, the branches become one."""
        self.waiting: dict[int, list[dto.Nomination]] = {}
        """Nominated levels the team is not on yet: each opens once nothing else leads to it."""
        for nomination in pending:
            number = nomination.level_number
            if number is None:
                continue
            if number in self.open:
                self.merging.setdefault(number, []).append(nomination)
            else:
                self.waiting.setdefault(number, []).append(nomination)

    def plan(self) -> list[Opening]:
        if self._is_game_passed():
            return [self._finish_game()]
        return [*self._merge(), *self._open_ready()]

    def _is_game_passed(self) -> bool:
        return not self.open and not self.waiting

    def _finish_game(self) -> Opening:
        return Opening(level_number=None, nominations=self.finish, lane=_lowest_lane(self.finish))

    def _merge(self) -> list[Opening]:
        return [
            Opening(
                level_number=number,
                nominations=nominations,
                lane=self.open[number].lane,
                branch=self.open[number],
            )
            for number, nominations in self.merging.items()
        ]

    def _open_ready(self) -> list[Opening]:
        openings = []
        taken = {branch.lane for branch in self.open.values()}
        for number in self._ready():
            nominations = self.waiting[number]
            lane = free_lane(_lowest_lane(nominations), taken)
            taken.add(lane)
            openings.append(Opening(level_number=number, nominations=nominations, lane=lane))
        return openings

    def _ready(self) -> list[int]:
        ready = [number for number in self.waiting if not self._is_held(number)]
        if self.waiting and not ready and not self.open:
            # levels of a cycle wait for each other: the team must not be left without a level
            ready = list(self.waiting)[:1]
            logger.warning("levels %s wait for each other, open %s", list(self.waiting), ready)
        return ready

    def _is_held(self, number: int) -> bool:
        """Something the team has open, or is about to have, can still lead to the level."""
        others = {*self.open, *self.waiting} - {number, *self._get_fork_siblings(number)}
        return any(self.graph.reaches(other, number) for other in others)

    def _get_fork_siblings(self, number: int) -> set[int]:
        """A fork opens all its levels at once, even if one of them leads to another."""
        parents = {nomination.level_time_id for nomination in self.waiting[number]}
        return {
            other
            for other, nominations in self.waiting.items()
            if parents & {nomination.level_time_id for nomination in nominations}
        }


def _lowest_lane(nominations: Sequence[dto.Nomination]) -> int:
    return min(nomination.lane for nomination in nominations)


def free_lane(preferred: int, taken: set[int]) -> int:
    if preferred not in taken:
        return preferred
    return next(lane for lane in range(len(taken) + 1) if lane not in taken)
