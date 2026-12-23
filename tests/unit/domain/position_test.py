from datetime import datetime, timedelta

import pytest

from shvatka.core.models import dto
from shvatka.core.models.dto import GameResults
from shvatka.core.models.enums import GameStatus
from shvatka.core.utils.datetime_utils import tz_utc

STARTED_AT = datetime(2026, 12, 23, 18, 0, tzinfo=tz_utc)
TEAM = dto.Team(id=1, name="team", captain=None, is_dummy=False, description=None)
GAME = dto.Game(
    id=10,
    author=dto.Player(id=1, can_be_author=True, is_dummy=False),
    name="game",
    status=GameStatus.started,
    manage_token="token",
    start_at=STARTED_AT,
    number=None,
    results=GameResults(published_chanel_id=None, results_picture_file_id=None, keys_url=None),
)


def level_time(id_: int, *, is_left: bool = False) -> dto.LevelTime:
    return dto.LevelTime(
        id=id_,
        game=GAME,
        team=TEAM,
        level_number=id_,
        start_at=STARTED_AT,
        finished_at=STARTED_AT + timedelta(minutes=5) if is_left else None,
    )


def test_a_left_level_is_not_a_branch():
    with pytest.raises(ValueError, match="already left"):
        dto.Position([level_time(1), level_time(2, is_left=True)])


def test_position_is_made_of_the_open_level_times():
    position = dto.Position.from_level_times([level_time(1, is_left=True), level_time(2)])

    assert [branch.id for branch in position.branches] == [2]
    assert position.get_branch(1) is None
    assert not position.is_finished


def test_team_that_left_every_level_has_finished():
    assert dto.Position.from_level_times([level_time(1, is_left=True)]).is_finished


def test_opened_since_skips_the_branches_that_were_open_before():
    previous = dto.Position([level_time(1), level_time(2)])
    current = dto.Position([level_time(2), level_time(3), level_time(4)])

    assert [branch.id for branch in current.opened_since(previous)] == [3, 4]
