"""When a date may hold a game: the one rule behind both the link and the sync."""

from datetime import date, timedelta

import pytest

from shvatka.core.season.rules import date_can_hold_game

DAY = date(2027, 6, 26)


@pytest.mark.parametrize("offset", [-3, -2, -1, 0, 1, 2, 3])
def test_a_game_within_the_window_may_sit_in_the_date(offset: int):
    assert date_can_hold_game(DAY, DAY + timedelta(days=offset))


@pytest.mark.parametrize("offset", [-4, 4, 21, -21])
def test_a_game_beyond_the_window_may_not(offset: int):
    assert not date_can_hold_game(DAY, DAY + timedelta(days=offset))


def test_the_window_is_the_one_the_offer_uses_and_can_be_widened():
    assert not date_can_hold_game(DAY, DAY + timedelta(days=5))
    assert date_can_hold_game(DAY, DAY + timedelta(days=5), window=timedelta(days=5))


def test_another_year_never_holds_even_one_day_away():
    # the season is one year: a date on 31 December cannot show a game of 1 January
    assert not date_can_hold_game(date(2027, 12, 31), date(2028, 1, 1))
    assert not date_can_hold_game(date(2028, 1, 1), date(2027, 12, 31))


def test_another_year_does_not_hold_inside_the_window_either():
    assert not date_can_hold_game(date(2027, 12, 30), date(2028, 1, 2))
