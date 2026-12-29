from datetime import datetime, timedelta
from itertools import pairwise

import pytest

from shvatka.core.games.level_router import LevelRouter
from shvatka.core.models import dto
from shvatka.core.services.game_stat import (
    get_game_spy,
    get_game_stat,
    get_typed_keys,
)
from shvatka.core.utils.datetime_utils import tz_utc
from shvatka.infrastructure.db.dao.complex.game_play import GamePlayerDaoImpl
from shvatka.infrastructure.db.dao.complex.key_log import TypedKeyGetterImpl
from shvatka.infrastructure.db.dao.complex.level_times import GameStatImpl
from shvatka.infrastructure.db.dao.holder import HolderDao
from tests.fixtures.game_fixtures import CurrentGameProviderMock, leave_for, level_up
from tests.fixtures.identity import MockIdentityProvider
from tests.mocks.datetime_mock import ClockMock


@pytest.mark.asyncio
async def test_game_level_times(finished_game: dto.FullGame, dao: HolderDao):
    game_stat = await get_game_stat(
        finished_game, MockIdentityProvider(player=finished_game.author), GameStatImpl(dao)
    )
    for team, level_times in game_stat.level_times.items():
        assert all(team.id == lt.team.id for lt in level_times)
        assert len(level_times) > 0
        for prev, curr in pairwise(level_times):
            assert prev.level_number <= curr.level_number


@pytest.mark.asyncio
async def test_game_log_keys(
    finished_game: dto.FullGame, gryffindor: dto.Team, slytherin: dto.Team, dao: HolderDao
):
    actual = await get_typed_keys(
        game=finished_game,
        identity=MockIdentityProvider(player=finished_game.author),
        dao=TypedKeyGetterImpl(dao),
    )
    assert len(actual[gryffindor]) == 5
    assert len(actual[slytherin]) == 3


@pytest.mark.asyncio
async def test_game_spy_started(started_game: dto.FullGame, dao: HolderDao, clock: ClockMock):
    assert started_game.start_at is not None
    clock.clear()
    clock.add_mock(tz=tz_utc, result=started_game.start_at + timedelta(seconds=10))
    clock.add_mock(tz=tz_utc, result=started_game.start_at + timedelta(seconds=10))
    game_stat = await get_game_spy(started_game, started_game.author, GameStatImpl(dao))
    assert len(clock.calls) == 2
    assert len(game_stat) == 2
    for level_time in game_stat:
        assert level_time.hint.number == 0
        assert level_time.hint.time == 0
        assert level_time.finished_at is None
        assert level_time.level_number == 0
        assert level_time.name_id == started_game.levels[level_time.level_number].name_id


@pytest.mark.asyncio
async def test_game_spy_with_first_and_last_hint(
    started_game: dto.FullGame, dao: HolderDao, clock: ClockMock
):
    assert started_game.start_at is not None
    clock.clear()
    clock.add_mock(tz=tz_utc, result=started_game.start_at + timedelta(seconds=10))
    clock.add_mock(tz=tz_utc, result=started_game.start_at + timedelta(minutes=6, seconds=1))
    game_stat = await get_game_spy(started_game, started_game.author, GameStatImpl(dao))
    assert len(clock.calls) == 2
    assert len(game_stat) == 2
    assert game_stat[1].hint.number == 3
    assert game_stat[1].hint.time == 6
    assert game_stat[1].finished_at is None
    assert game_stat[1].level_number == 0

    assert game_stat[0].hint.number == 0
    assert game_stat[0].hint.time == 0
    assert game_stat[0].finished_at is None
    assert game_stat[0].level_number == 0


@pytest.mark.asyncio
async def test_game_spy_with_second_level_first_and_last_hint(
    started_game: dto.FullGame,
    gryffindor: dto.Team,
    slytherin: dto.Team,
    dao: HolderDao,
    clock: ClockMock,
):
    assert started_game.start_at is not None
    await level_up(gryffindor, started_game, 1, dao)
    await level_up(slytherin, started_game, 1, dao)
    await dao.commit()
    clock.clear()
    clock.add_mock(tz=tz_utc, result=datetime.now(tz_utc) + timedelta(seconds=10))
    clock.add_mock(tz=tz_utc, result=datetime.now(tz_utc) + timedelta(minutes=1))
    clock.add_mock(tz=tz_utc, result=datetime.now(tz_utc) + timedelta(seconds=10))
    clock.add_mock(tz=tz_utc, result=datetime.now(tz_utc) + timedelta(minutes=5))
    game_stat = await get_game_spy(started_game, started_game.author, GameStatImpl(dao))
    assert len(clock.calls) == 4
    assert len(game_stat) == 2
    assert game_stat[1].hint.number == 3
    assert game_stat[1].hint.time == 5
    assert game_stat[1].finished_at is None
    assert game_stat[1].level_number == 1

    assert game_stat[0].hint.number == 1
    assert game_stat[0].hint.time == 1
    assert game_stat[0].finished_at is None
    assert game_stat[0].level_number == 1


@pytest.mark.asyncio
async def test_level_up_closes_the_level_it_leaves(
    started_game: dto.FullGame,
    gryffindor: dto.Team,
    slytherin: dto.Team,
    dao: HolderDao,
    check_dao: HolderDao,
):
    [first] = (await dao.level_time.get_position(gryffindor, started_game)).branches
    left_at = [first.start_at + timedelta(minutes=m) for m in (10, 25)]
    leave = LevelRouter(GamePlayerDaoImpl(dao), CurrentGameProviderMock(started_game))
    for level_number, at in zip([1, None], left_at, strict=True):
        [level_time] = (await dao.level_time.get_position(gryffindor, started_game)).branches
        await leave(gryffindor, level_time, leave_for(started_game, level_number), at)
    await dao.commit()

    moved = await check_dao.level_time.get_team_level_times(gryffindor, started_game)
    # the finish is no level: it only closes the last one
    assert [(lt.level_number, lt.finished_at) for lt in moved] == [
        (0, left_at[0]),
        (1, left_at[1]),
    ]
    assert await GamePlayerDaoImpl(check_dao).is_team_finished(gryffindor, started_game)
    assert not await GamePlayerDaoImpl(check_dao).is_team_finished(slytherin, started_game)
    waiting = await check_dao.level_time.get_team_level_times(slytherin, started_game)
    assert [lt.finished_at for lt in waiting] == [None]
