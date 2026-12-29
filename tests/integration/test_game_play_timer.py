"""A level timer: on its own, and racing a key of the same team (issue #421)."""

import copy
import uuid
from datetime import timedelta

import pytest
import pytest_asyncio
from adaptix import Retort
from dishka import AsyncContainer

from shvatka.core.games.interactors import CheckKeyInteractor, GamePlayTimerInteractor
from shvatka.core.games.level_router import LevelRouter
from shvatka.core.interfaces.clients.file_storage import FileGateway
from shvatka.core.models import dto, enums
from shvatka.core.models.dto import scn
from shvatka.core.services.game import upsert_game
from shvatka.core.services.key import KeyProcessor, TimerProcessor
from shvatka.core.views.game import InputContainer
from shvatka.infrastructure.db.dao.complex.game import GameUpserterImpl
from shvatka.infrastructure.db.dao.complex.game_play import GamePlayerDaoImpl
from shvatka.infrastructure.db.dao.holder import HolderDao
from shvatka.infrastructure.scheduler.dto import SchedulerContainer
from tests.fixtures.game_fixtures import CurrentGameProviderMock, add_waivers, set_game_started
from tests.fixtures.identity import MockIdentityProvider
from tests.mocks.game_log import GameLogWriterMock
from tests.mocks.game_view import GameViewMock
from tests.mocks.org_notifier import OrgNotifierMock
from tests.mocks.scheduler_mock import SchedulerMock
from tests.mocks.view_sender import ViewSenderMock
from tests.utils.concurrency import CommitHeldDao, second_waited_for_first

TIMER_MINUTES = 10
TIMER_EFFECTS_ID = uuid.UUID("019d16d6-95f5-7c85-bae6-7a1a849300aa")
LEVEL_UP_TIMER = {
    "type": "EFFECTS_TIMER",
    "action_time": TIMER_MINUTES,
    "effects": {"id": str(TIMER_EFFECTS_ID), "level_up": True},
}


class MockInputContainer(InputContainer):
    pass


def with_level_up_timer_on_first_level(raw: scn.RawGameScenario) -> scn.RawGameScenario:
    document = copy.deepcopy(raw.scn)
    document["levels"][0]["conditions"].append(LEVEL_UP_TIMER)
    return scn.RawGameScenario(scn=document, files=raw.files)


@pytest_asyncio.fixture
async def started_timed_game(
    complex_scn: scn.RawGameScenario,
    gryffindor: dto.Team,
    slytherin: dto.Team,
    author: dto.Player,
    harry: dto.Player,
    ron: dto.Player,
    hermione: dto.Player,
    draco: dto.Player,
    dao: HolderDao,
    dishka_request: AsyncContainer,
    retort: Retort,
    file_gateway: FileGateway,
) -> dto.FullGame:
    game = await upsert_game(
        with_level_up_timer_on_first_level(complex_scn),
        author,
        GameUpserterImpl(dao),
        retort,
        file_gateway,
    )
    await dao.commit()
    game = await add_waivers(
        game=game,
        gryffindor=gryffindor,
        slytherin=slytherin,
        author=author,
        harry=harry,
        ron=ron,
        hermione=hermione,
        draco=draco,
        dao=dao,
        request_dishka=dishka_request,
    )
    return await set_game_started(game, [gryffindor, slytherin], dao)


def make_timer(
    dao: GamePlayerDaoImpl,
    holder: HolderDao,
    game: dto.FullGame,
    scheduler: SchedulerMock,
    view: GameViewMock,
) -> GamePlayTimerInteractor:
    current_game = CurrentGameProviderMock(game, holder.waiver)
    return GamePlayTimerInteractor(
        dao=dao,
        sender=ViewSenderMock(view, OrgNotifierMock(), GameLogWriterMock()),
        scheduler=scheduler,
        current_game=current_game,
        processor=TimerProcessor(
            dao=dao, current_game=current_game, level_router=LevelRouter(dao, current_game)
        ),
    )


def make_key_checker(
    dao: GamePlayerDaoImpl,
    holder: HolderDao,
    game: dto.FullGame,
    scheduler: SchedulerMock,
) -> CheckKeyInteractor:
    current_game = CurrentGameProviderMock(game, holder.waiver)
    return CheckKeyInteractor(
        dao=dao,
        sender=ViewSenderMock(GameViewMock(), OrgNotifierMock(), GameLogWriterMock()),
        scheduler=scheduler,
        current_game=current_game,
        key_processor=KeyProcessor(
            dao=dao, current_game=current_game, level_router=LevelRouter(dao, current_game)
        ),
    )


async def type_key(
    dao: HolderDao,
    game: dto.FullGame,
    scheduler: SchedulerMock,
    player: dto.Player,
    team: dto.Team,
    key: str,
) -> None:
    await make_key_checker(GamePlayerDaoImpl(dao), dao, game, scheduler)(
        key=key,
        identity=MockIdentityProvider(player=player, team=team),
        input_container=MockInputContainer(),
    )


async def timer_events(dao: HolderDao, team: dto.Team, game: dto.Game) -> list[dto.GameEvent]:
    # a key levelling up saves an event of its own, so pick the timer's by its effects
    events = await dao.events.get_team_events(team, game.id)
    return [e for e in events if e.effects.id == TIMER_EFFECTS_ID]


@pytest.mark.asyncio
async def test_timer_levels_up_at_its_time(
    dao: HolderDao,
    check_dao: HolderDao,
    scheduler: SchedulerMock,
    gryffindor: dto.Team,
    started_timed_game: dto.FullGame,
):
    game = started_timed_game
    [first] = (await dao.level_time.get_position(gryffindor, game)).branches
    view = GameViewMock()

    await make_timer(GamePlayerDaoImpl(dao), dao, game, scheduler, view)(
        team_id=gryffindor.id,
        # fired late: the level still counts as left at the timer's own time
        now=first.start_at + timedelta(minutes=TIMER_MINUTES + 1),
        started_level_time_id=first.id,
        input_container=SchedulerContainer(),
    )

    level_times = await check_dao.level_time.get_team_level_times(gryffindor, game)
    assert [lt.level_number for lt in level_times] == [0, 1]
    assert level_times[1].start_at == first.start_at + timedelta(minutes=TIMER_MINUTES)
    assert level_times[0].finished_at == level_times[1].start_at
    assert level_times[1].finished_at is None
    assert [e.effects.id for e in await timer_events(check_dao, gryffindor, game)] == [
        TIMER_EFFECTS_ID
    ]
    view.assert_send_only_puzzle(gryffindor, game.levels[1])


@pytest.mark.asyncio
async def test_timer_closes_only_its_own_branch(
    dao: HolderDao,
    check_dao: HolderDao,
    scheduler: SchedulerMock,
    gryffindor: dto.Team,
    started_timed_game: dto.FullGame,
):
    game = started_timed_game
    [first] = (await dao.level_time.get_position(gryffindor, game)).branches
    # reached later, so the level of the timer is not the latest one
    other = await dao.level_time.set_to_level(
        gryffindor, game, 1, at=first.start_at + timedelta(minutes=1)
    )
    await dao.commit()
    view = GameViewMock()

    await make_timer(GamePlayerDaoImpl(dao), dao, game, scheduler, view)(
        team_id=gryffindor.id,
        now=first.start_at + timedelta(minutes=TIMER_MINUTES),
        started_level_time_id=first.id,
        input_container=SchedulerContainer(),
    )

    # the timer leads to the level the team has open already: the branches merge there
    position = await check_dao.level_time.get_position(gryffindor, game)
    assert [branch.id for branch in position.branches] == [other.id]
    assert await check_dao.nomination.get_pending(gryffindor, game) == []
    [event] = await timer_events(check_dao, gryffindor, game)
    assert event.level_time_id == first.id
    assert view.send_puzzle_calls == []


@pytest.mark.asyncio
async def test_timer_too_early_does_nothing(
    dao: HolderDao,
    check_dao: HolderDao,
    scheduler: SchedulerMock,
    gryffindor: dto.Team,
    started_timed_game: dto.FullGame,
):
    game = started_timed_game
    [first] = (await dao.level_time.get_position(gryffindor, game)).branches

    await make_timer(GamePlayerDaoImpl(dao), dao, game, scheduler, GameViewMock())(
        team_id=gryffindor.id,
        now=first.start_at + timedelta(minutes=TIMER_MINUTES - 1),
        started_level_time_id=first.id,
        input_container=SchedulerContainer(),
    )

    level_times = await check_dao.level_time.get_team_level_times(gryffindor, game)
    assert [lt.level_number for lt in level_times] == [0]
    assert await timer_events(check_dao, gryffindor, game) == []


@pytest.mark.asyncio
async def test_timer_of_a_passed_level_does_nothing(
    dao: HolderDao,
    check_dao: HolderDao,
    scheduler: SchedulerMock,
    harry: dto.Player,
    gryffindor: dto.Team,
    started_timed_game: dto.FullGame,
):
    game = started_timed_game
    [first] = (await dao.level_time.get_position(gryffindor, game)).branches
    await type_key(dao, game, scheduler, harry, gryffindor, "SH123")
    await type_key(dao, game, scheduler, harry, gryffindor, "SH321")

    await make_timer(GamePlayerDaoImpl(dao), dao, game, scheduler, GameViewMock())(
        team_id=gryffindor.id,
        now=first.start_at + timedelta(minutes=TIMER_MINUTES),
        started_level_time_id=first.id,
        input_container=SchedulerContainer(),
    )

    level_times = await check_dao.level_time.get_team_level_times(gryffindor, game)
    assert [lt.level_number for lt in level_times] == [0, 1]
    assert await timer_events(check_dao, gryffindor, game) == []


@pytest.mark.asyncio
async def test_timer_waits_for_a_key_levelling_up(
    dishka: AsyncContainer,
    dao: HolderDao,
    check_dao: HolderDao,
    scheduler: SchedulerMock,
    harry: dto.Player,
    gryffindor: dto.Team,
    started_timed_game: dto.FullGame,
):
    game = started_timed_game
    [first] = (await dao.level_time.get_position(gryffindor, game)).branches
    await type_key(dao, game, scheduler, harry, gryffindor, "SH123")

    async with dishka() as key_request, dishka() as timer_request:
        key_holder = await key_request.get(HolderDao)
        timer_holder = await timer_request.get(HolderDao)
        held = CommitHeldDao(key_holder)
        check_key = make_key_checker(held, key_holder, game, scheduler)
        timer = make_timer(
            GamePlayerDaoImpl(timer_holder), timer_holder, game, scheduler, GameViewMock()
        )
        waited = await second_waited_for_first(
            held,
            lambda: check_key(
                key="SH321",
                identity=MockIdentityProvider(player=harry, team=gryffindor),
                input_container=MockInputContainer(),
            ),
            lambda: timer(
                team_id=gryffindor.id,
                now=first.start_at + timedelta(minutes=TIMER_MINUTES),
                started_level_time_id=first.id,
                input_container=SchedulerContainer(),
            ),
        )

    assert waited, "the timer was processed before the key was committed"
    level_times = await check_dao.level_time.get_team_level_times(gryffindor, game)
    assert [lt.level_number for lt in level_times] == [0, 1]
    assert await timer_events(check_dao, gryffindor, game) == []


@pytest.mark.asyncio
async def test_key_waits_for_a_timer_levelling_up(
    dishka: AsyncContainer,
    dao: HolderDao,
    check_dao: HolderDao,
    scheduler: SchedulerMock,
    harry: dto.Player,
    gryffindor: dto.Team,
    started_timed_game: dto.FullGame,
):
    game = started_timed_game
    [first] = (await dao.level_time.get_position(gryffindor, game)).branches
    await type_key(dao, game, scheduler, harry, gryffindor, "SH123")

    async with dishka() as timer_request, dishka() as key_request:
        timer_holder = await timer_request.get(HolderDao)
        key_holder = await key_request.get(HolderDao)
        held = CommitHeldDao(timer_holder)
        timer = make_timer(held, timer_holder, game, scheduler, GameViewMock())
        check_key = make_key_checker(GamePlayerDaoImpl(key_holder), key_holder, game, scheduler)
        waited = await second_waited_for_first(
            held,
            lambda: timer(
                team_id=gryffindor.id,
                now=first.start_at + timedelta(minutes=TIMER_MINUTES),
                started_level_time_id=first.id,
                input_container=SchedulerContainer(),
            ),
            lambda: check_key(
                key="SH321",
                identity=MockIdentityProvider(player=harry, team=gryffindor),
                input_container=MockInputContainer(),
            ),
        )

    assert waited, "the key was processed before the timer was committed"
    level_times = await check_dao.level_time.get_team_level_times(gryffindor, game)
    assert [lt.level_number for lt in level_times] == [0, 1]
    assert [e.effects.id for e in await timer_events(check_dao, gryffindor, game)] == [
        TIMER_EFFECTS_ID
    ]
    # the timer moved the team on first, so the key is checked against level 1
    last_key = next(k for k in await check_dao.key_time.get_typed_keys(game) if k.text == "SH321")
    assert (last_key.level_number, last_key.type_) == (1, enums.KeyType.wrong)
