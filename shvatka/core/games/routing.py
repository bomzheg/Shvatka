"""Which levels a team gets when it leaves one (SHEP-0004)."""

import logging
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Self

from shvatka.core.interfaces.dal.game_play import GamePlayerDao
from shvatka.core.models import dto

logger = logging.getLogger(__name__)


class RoutingGraph:
    def __init__(self, edges: dict[int, set[int]]) -> None:
        self.reachable = {level: self._walk(level, edges) for level in edges}

    @classmethod
    def from_game(cls, game: dto.FullGame) -> Self:
        numbers = {level.name_id: number for number, level in enumerate(game.levels)}
        edges: dict[int, set[int]] = {}
        for number, level in enumerate(game.levels):
            edges[number] = set()
            exits = [e.next_level for e in level.scenario.get_effects() if e.level_up]
            if level.scenario.conditions.get_default_key_conditions():
                exits.append(None)
            for name_id in exits:
                target = number + 1 if name_id is None else numbers.get(name_id)
                if target is not None and target < len(game.levels):
                    edges[number].add(target)
        return cls(edges)

    def reaches(self, from_: int, to: int) -> bool:
        """A level reaches itself only through a cycle."""
        return to in self.reachable.get(from_, ())

    @staticmethod
    def _walk(start: int, edges: dict[int, set[int]]) -> set[int]:
        seen: set[int] = set()
        queue = [start]
        while queue:
            new = edges.get(queue.pop(), set()) - seen
            seen |= new
            queue.extend(new)
        return seen


@dataclass(frozen=True, kw_only=True)
class Opening:
    level_number: int | None
    """None is the finish: there is nothing to open."""
    nominations: Sequence[dto.Nomination]
    lane: int
    branch: dto.LevelTime | None = None
    """Set when the team is on that level already, so the branches just merge."""


def plan_openings(
    graph: RoutingGraph, position: dto.Position, pending: Iterable[dto.Nomination]
) -> list[Opening]:
    """The nominated targets that nothing the team has or is going to have can still reach."""
    finish: list[dto.Nomination] = []
    targets: dict[int, list[dto.Nomination]] = {}
    for nomination in pending:
        if nomination.level_number is None:
            finish.append(nomination)
        else:
            targets.setdefault(nomination.level_number, []).append(nomination)

    openings = []
    open_ = {branch.level_number: branch for branch in position.branches}
    for number, branch in open_.items():
        if number in targets:
            nominations = targets.pop(number)
            openings.append(
                Opening(
                    level_number=number, nominations=nominations, lane=branch.lane, branch=branch
                )
            )

    ready = [
        number
        for number in targets
        if not any(graph.reaches(other, number) for other in {*open_, *targets} - {number})
    ]
    if targets and not ready and not open_:
        # levels of a cycle wait for each other: the team must not be left without a level
        ready = list(targets)[:1]
        logger.warning("nominated levels %s wait for each other, open %s", list(targets), ready)
    lanes = {branch.lane for branch in position.branches}
    for number in ready:
        lane = _choose_lane(min(n.lane for n in targets[number]), lanes)
        lanes.add(lane)
        openings.append(Opening(level_number=number, nominations=targets[number], lane=lane))

    if finish and not open_ and not targets:
        openings.append(
            Opening(level_number=None, nominations=finish, lane=min(n.lane for n in finish))
        )
    return openings


def _choose_lane(preferred: int, taken: Collection[int]) -> int:
    if preferred not in taken:
        return preferred
    return next(lane for lane in range(len(taken) + 1) if lane not in taken)


class LevelLeaver:
    """Closes a branch and opens every level that waited only for it.

    Call it under the team's lock (SHEP-0021): two branches closing at once must see each other.
    """

    def __init__(self, dao: GamePlayerDao) -> None:
        self.dao = dao

    async def __call__(
        self,
        team: dto.Team,
        level_time: dto.LevelTime,
        game: dto.FullGame,
        targets: Sequence[int | None],
        at: datetime,
    ) -> None:
        """
        :param targets: numbers of the levels to go to; None is the finish
        """
        await self.dao.close_branch(level_time, at=at)
        await self.dao.nominate(level_time, targets, at=at)
        openings = plan_openings(
            graph=RoutingGraph.from_game(game),
            position=await self.dao.get_position(team, game),
            pending=await self.dao.get_pending_nominations(team, game),
        )
        for opening in openings:
            # a timer closes its branch at the planned moment, which may be earlier than
            # the moment another branch has already been closed at
            opened_at = max(at, *(n.nominated_at for n in opening.nominations))
            branch = opening.branch
            if branch is None and opening.level_number is not None:
                branch = await self.dao.open_branch(
                    team, game, opening.level_number, lane=opening.lane, at=opened_at
                )
            await self.dao.discharge(opening.nominations, branch, at=opened_at)
