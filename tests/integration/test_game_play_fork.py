"""A game whose scenario forks (SHEP-0004), played from the first level to the finish."""

import uuid
from collections.abc import Awaitable, Callable
from datetime import timedelta

import pytest
import pytest_asyncio
from adaptix import Retort
from dishka import AsyncContainer

from shvatka.core.games.interactors import CheckKeyInteractor, GamePlayTimerInteractor
from shvatka.core.games.level_router import LevelRouter
from shvatka.core.interfaces.clients.file_storage import FileGateway
from shvatka.core.models import dto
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

TIMER_MINUTES = 10
TypeKey = Callable[[str], Awaitable[list[tuple[str, int]]]]


class MockInputContainer(InputContainer):
    pass


def effects(*, level_up: bool, next_level: list[str] | None) -> dict:
    return {"id": str(uuid.uuid4()), "level_up": level_up, "next_level": next_level}


def key(text: str, *, level_up: bool = True, next_level: list[str] | None) -> dict:
    return {
        "type": "EFFECTS_KEY",
        "keys": [text],
        "effects": effects(level_up=level_up, next_level=next_level),
    }


def level(id_: str, *conditions: dict) -> dict:
    return {
        "id": id_,
        "__model_version__": 2,
        "time_hints": [{"time": 0, "hint": [{"type": "text", "text": id_}]}],
        "conditions": list(conditions),
    }


FORKED_SCN = {
    "name": "Forked game",
    "__model_version__": 2,
    "files": [],
    "levels": [
        level(
            "start",
            key("SHFORK", next_level=["field", "brain"]),
            {
                "type": "EFFECTS_TIMER",
                "action_time": TIMER_MINUTES,
                "effects": effects(level_up=False, next_level=["side"]),
            },
        ),
        level("field", key("SHFIELD", next_level=["last"])),
        level(
            "brain",
            key("SHBRAIN", next_level=["last"]),
            key("SHSIDE", level_up=False, next_level=["side"]),
        ),
        level("side", key("SHKNIGHT", next_level=[])),
        level("last", {"type": "WIN_KEY", "keys": ["SHLAST"]}),
    ],
}


@pytest_asyncio.fixture
async def started_forked_game(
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
    raw = scn.RawGameScenario(scn=FORKED_SCN, files={})
    game = await upsert_game(raw, author, GameUpserterImpl(dao), retort, file_gateway)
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


@pytest.fixture
def view() -> GameViewMock:
    return GameViewMock()


async def get_open(
    game: dto.FullGame, team: dto.Team, check_dao: HolderDao
) -> list[tuple[str, int]]:
    """Names and lanes of the levels the team is on."""
    position = await check_dao.level_time.get_position(team, game)
    await check_dao.session.rollback()
    return [(game.levels[b.level_number].name_id, b.lane) for b in position.branches]


@pytest.fixture
def type_key(
    dao: HolderDao,
    check_dao: HolderDao,
    scheduler: SchedulerMock,
    harry: dto.Player,
    gryffindor: dto.Team,
    started_forked_game: dto.FullGame,
    view: GameViewMock,
) -> TypeKey:
    current_game = CurrentGameProviderMock(started_forked_game, dao.waiver)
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

    async def type_key_(text: str) -> list[tuple[str, int]]:
        await check_key(
            key=text,
            identity=MockIdentityProvider(player=harry, team=gryffindor),
            input_container=MockInputContainer(),
        )
        return await get_open(started_forked_game, gryffindor, check_dao)

    return type_key_


def left(view: GameViewMock) -> list[str]:
    levels = [level_.name_id for _, level_ in view.level_left_calls]
    view.level_left_calls.clear()
    return levels


def sent(view: GameViewMock) -> list[str]:
    levels = [level_.name_id for _, level_ in view.send_puzzle_calls]
    view.send_puzzle_calls.clear()
    return levels


@pytest.mark.asyncio
async def test_fork_and_join(type_key: TypeKey, view: GameViewMock, gryffindor: dto.Team):
    assert await type_key("SHFORK") == [("field", 0), ("brain", 1)]
    assert sent(view) == ["field", "brain"]
    assert left(view) == ["start"]

    assert await type_key("SHFIELD") == [("brain", 1)]
    assert sent(view) == []
    assert left(view) == ["field"]
    assert view.game_finished_calls == []

    assert await type_key("SHBRAIN") == [("last", 0)]
    assert sent(view) == ["last"]

    assert await type_key("SHLAST") == []
    view.assert_game_finished_only(gryffindor)


@pytest.mark.asyncio
async def test_fork_that_keeps_its_level(
    type_key: TypeKey, view: GameViewMock, gryffindor: dto.Team
):
    await type_key("SHFORK")
    sent(view)

    left(view)

    assert await type_key("SHSIDE") == [("field", 0), ("brain", 1), ("side", 2)]
    assert sent(view) == ["side"]
    assert left(view) == []
    assert await type_key("SHSIDE") == [("field", 0), ("brain", 1), ("side", 2)]
    assert sent(view) == []

    await type_key("SHFIELD")
    # the side level never leads to the last one, so it doesn't hold it
    assert await type_key("SHBRAIN") == [("side", 2), ("last", 0)]
    assert sent(view) == ["last"]

    # one half is at the finish, the other one still plays
    assert await type_key("SHLAST") == [("side", 2)]
    assert view.game_finished_calls == []
    assert await type_key("SHKNIGHT") == []
    view.assert_game_finished_only(gryffindor)


@pytest.mark.asyncio
async def test_timer_opens_a_level_next_to_its_own(
    dao: HolderDao,
    check_dao: HolderDao,
    scheduler: SchedulerMock,
    gryffindor: dto.Team,
    started_forked_game: dto.FullGame,
    view: GameViewMock,
):
    game = started_forked_game
    [first] = (await dao.level_time.get_position(gryffindor, game)).branches
    current_game = CurrentGameProviderMock(game, dao.waiver)
    game_dao = GamePlayerDaoImpl(dao)
    planned_at = first.start_at + timedelta(minutes=TIMER_MINUTES)
    timer = GamePlayTimerInteractor(
        dao=game_dao,
        sender=ViewSenderMock(view, OrgNotifierMock(), GameLogWriterMock()),
        scheduler=scheduler,
        current_game=current_game,
        processor=TimerProcessor(
            dao=game_dao,
            current_game=current_game,
            level_router=LevelRouter(game_dao, current_game),
        ),
    )

    await timer(
        team_id=gryffindor.id,
        now=planned_at + timedelta(seconds=3),
        started_level_time_id=first.id,
        input_container=SchedulerContainer(),
    )

    assert await get_open(game, gryffindor, check_dao) == [("start", 0), ("side", 1)]
    [_, side] = await check_dao.level_time.get_team_level_times(gryffindor, game)
    assert side.start_at == planned_at
    assert sent(view) == ["side"]
