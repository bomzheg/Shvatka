from datetime import timedelta

import pytest

from shvatka.core.games.openings import OpeningPlanner
from shvatka.core.games.routing import RoutingGraph
from shvatka.core.models import dto
from tests.unit.domain.position_test import GAME, STARTED_AT, TEAM


def branch(level_number: int, lane: int = 0) -> dto.LevelTime:
    return dto.LevelTime(
        id=100 + level_number,
        game=GAME,
        team=TEAM,
        level_number=level_number,
        start_at=STARTED_AT,
        lane=lane,
    )


def nominated(*targets: tuple[int | None, int], by_fork: bool = False) -> list[dto.Nomination]:
    return [
        dto.Nomination(
            id=i,
            level_number=level,
            level_time_id=0 if by_fork else i,
            lane=lane,
            nominated_at=STARTED_AT + timedelta(minutes=i),
        )
        for i, (level, lane) in enumerate(targets)
    ]


def plan(
    edges: dict[int, set[int]],
    *open_: dto.LevelTime,
    pending: list[dto.Nomination],
) -> list[tuple[int | None, int]]:
    openings = OpeningPlanner(RoutingGraph(edges), dto.Position(list(open_)), pending).plan()
    return [(o.level_number, o.lane) for o in openings]


# 4 forks into 50 and 51
JOIN = {4: {50, 51}, 50: {6}, 51: {6}, 6: set()}
APART = {4: {50, 51}, 50: {6}, 51: {7}, 6: set(), 7: set()}
FAR = {4: {50, 51}, 50: {6}, 51: {52}, 52: {6}, 6: set()}
# 51 may skip 6, and 6 leads to 7
SKIP = {4: {50, 51}, 50: {6}, 51: {6, 7}, 6: {7}, 7: set()}


def test_level_up_in_a_chain_opens_the_next_level():
    assert plan({0: {1}, 1: set()}, pending=nominated((1, 0))) == [(1, 0)]


def test_level_may_lead_to_itself():
    assert plan({0: {0}}, pending=nominated((0, 0))) == [(0, 0)]


def test_fork_gives_the_first_target_the_lane_of_its_parent():
    assert plan(JOIN, pending=nominated((50, 0), (51, 0), by_fork=True)) == [(50, 0), (51, 1)]


@pytest.mark.parametrize("graph", [JOIN, FAR])
def test_join_waits_for_a_branch_that_can_still_reach_it(graph: dict[int, set[int]]):
    assert plan(graph, branch(51, lane=1), pending=nominated((6, 0))) == []


def test_join_opens_once_in_the_lowest_lane():
    assert plan(JOIN, pending=nominated((6, 1), (6, 0))) == [(6, 0)]


def test_chains_that_never_meet_do_not_wait():
    assert plan(APART, branch(51, lane=1), pending=nominated((6, 0))) == [(6, 0)]


def test_unrelated_targets_open_together():
    both_ways = {**APART, 51: {6, 7}}
    assert plan(both_ways, pending=nominated((6, 0), (7, 1))) == [(6, 0), (7, 1)]


def test_target_waits_for_another_target_that_leads_to_it():
    pending = nominated((6, 0), (7, 1))
    assert plan(SKIP, pending=pending) == [(6, 0)]
    # and joins there, when 6 is left for 7 too
    assert plan(SKIP, branch(6), pending=pending[1:]) == []
    assert plan(SKIP, pending=nominated((7, 1), (7, 0))) == [(7, 0)]


def test_finish_waits_for_everything():
    finish = (None, 0)
    assert plan(APART, branch(51, lane=1), pending=nominated(finish)) == []
    assert plan(APART, pending=nominated(finish, (7, 1))) == [(7, 1)]
    assert plan(APART, pending=nominated(finish, (None, 1))) == [(None, 0)]


def test_target_that_is_open_already_opens_nothing():
    open_ = branch(6, lane=2)
    [opening] = OpeningPlanner(
        RoutingGraph(APART), dto.Position([open_]), nominated((6, 0))
    ).plan()
    assert opening.branch == open_


def test_targets_waiting_for_each_other_do_not_stop_the_team():
    cycle = {0: {1}, 1: {0}}
    assert plan(cycle, pending=nominated((1, 0), (0, 1))) == [(1, 0)]


def test_occupied_lane_is_not_shared():
    assert plan(APART, branch(51, lane=0), pending=nominated((6, 0))) == [(6, 1)]


def test_fork_opens_all_its_levels_even_if_they_lead_to_each_other():
    retry = {4: {50, 51}, 50: {4, 6}, 51: {4, 6}, 6: set()}
    fork = nominated((50, 0), (51, 0), by_fork=True)
    assert plan(retry, pending=fork) == [(50, 0), (51, 1)]
    assert plan(retry, pending=nominated((50, 0), (51, 0))) == [(50, 0)]
