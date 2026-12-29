"""A team on several levels at once (SHEP-0004). No scenario can put it there yet."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from shvatka.core.games.interactors import CheckKeyInteractor
from shvatka.core.games.level_router import LevelRouter
from shvatka.core.models import dto
from shvatka.core.services.game_stat import get_game_spy
from shvatka.core.services.key import KeyProcessor
from shvatka.core.views.game import InputContainer
from shvatka.infrastructure.db import models
from shvatka.infrastructure.db.dao.complex.game_play import GamePlayerDaoImpl
from shvatka.infrastructure.db.dao.complex.level_times import GameStatImpl
from shvatka.infrastructure.db.dao.holder import HolderDao
from tests.fixtures.game_fixtures import CurrentGameProviderMock, leave_for
from tests.fixtures.identity import MockIdentityProvider
from tests.mocks.game_log import GameLogWriterMock
from tests.mocks.game_view import GameViewMock
from tests.mocks.org_notifier import OrgNotifierMock
from tests.mocks.scheduler_mock import SchedulerMock
from tests.mocks.view_sender import ViewSenderMock


class MockInputContainer(InputContainer):
    pass


@pytest.mark.asyncio
async def test_key_moves_only_the_branch_that_knows_it(
    dao: HolderDao,
    check_dao: HolderDao,
    scheduler: SchedulerMock,
    harry: dto.Player,
    gryffindor: dto.Team,
    started_routed_game: dto.FullGame,
):
    game = started_routed_game
    [first] = (await dao.level_time.get_position(gryffindor, game)).branches
    third = await dao.level_time.set_to_level(gryffindor, game, 2)
    await dao.commit()
    view = GameViewMock()
    current_game = CurrentGameProviderMock(game, dao.waiver)
    game_dao = GamePlayerDaoImpl(dao)
    check_key = CheckKeyInteractor(
        dao=game_dao,
        sender=ViewSenderMock(view, OrgNotifierMock(), GameLogWriterMock()),
        scheduler=scheduler,
        current_game=current_game,
        key_processor=KeyProcessor(
            dao=game_dao,
            current_game=current_game,
            level_router=LevelRouter(game_dao, current_game),
        ),
    )

    async def type_key(key: str) -> list[int]:
        await check_key(
            key=key,
            identity=MockIdentityProvider(player=harry, team=gryffindor),
            input_container=MockInputContainer(),
        )
        position = await check_dao.level_time.get_position(gryffindor, game)
        await check_dao.session.rollback()
        return [branch.level_number for branch in position.branches]

    assert await type_key("SHWRONG") == [0, 2]

    # the last level is left, but the team is still on the first one
    assert await type_key("SH3") == [0]
    assert view.game_finished_calls == []
    assert view.send_puzzle_calls == []

    assert await type_key("SH1") == [1]
    view.assert_send_only_puzzle(gryffindor, game.levels[1])
    assert await type_key("SH2") == [2]
    view.assert_send_only_puzzle(gryffindor, game.levels[2])
    assert await type_key("SH3") == []
    view.assert_game_finished_only(gryffindor)

    keys = (await check_dao.key_time.get_typed_key_grouped(game))[gryffindor]
    assert [(k.text, k.level_number) for k in sorted(keys, key=lambda k: k.at)] == [
        ("SHWRONG", first.level_number),
        ("SH3", third.level_number),
        ("SH1", 0),
        ("SH2", 1),
        ("SH3", 2),
    ]


@pytest.mark.asyncio
async def test_spy_shows_every_open_branch(
    dao: HolderDao,
    gryffindor: dto.Team,
    started_routed_game: dto.FullGame,
):
    game = started_routed_game
    await dao.level_time.set_to_level(gryffindor, game, 2)
    await dao.commit()

    spy = await get_game_spy(game, game.author, GameStatImpl(dao))

    assert [lt.level_number for lt in spy if lt.team.id == gryffindor.id] == [0, 2]


@pytest.mark.asyncio
async def test_join_opens_once_the_last_branch_is_closed(
    dao: HolderDao,
    check_dao: HolderDao,
    gryffindor: dto.Team,
    started_routed_game: dto.FullGame,
):
    game = started_routed_game
    [first] = (await dao.level_time.get_position(gryffindor, game)).branches
    second = await dao.level_time.set_to_level(gryffindor, game, 1, at=first.start_at, lane=1)
    leave = LevelRouter(GamePlayerDaoImpl(dao), CurrentGameProviderMock(game))
    second_left, first_left = (first.start_at + timedelta(minutes=m) for m in (20, 50))

    await leave(gryffindor, second, leave_for(game, 2), at=second_left)
    await dao.commit()

    position = await check_dao.level_time.get_position(gryffindor, game)
    assert [branch.id for branch in position.branches] == [first.id]
    [waiting] = await check_dao.nomination.get_pending(gryffindor, game)
    assert (waiting.level_number, waiting.lane, waiting.nominated_at) == (2, 1, second_left)
    await check_dao.session.rollback()

    await leave(gryffindor, first, leave_for(game, 2), at=first_left)
    await dao.commit()

    [joined] = (await check_dao.level_time.get_position(gryffindor, game)).branches
    assert (joined.level_number, joined.lane, joined.start_at) == (2, 0, first_left)
    assert await check_dao.nomination.get_pending(gryffindor, game) == []
    rows = (await check_dao.session.scalars(select(models.Nomination))).all()
    assert {(row.level_time_id, row.discharged_at, row.opened_level_time_id) for row in rows} == {
        (second.id, first_left, joined.id),
        (first.id, first_left, joined.id),
    }
