import copy
import uuid
from datetime import datetime

import pytest
import pytest_asyncio
from adaptix import Retort
from dishka import AsyncContainer

from shvatka.core.games.dto import BonusSource
from shvatka.core.games.editor_interactors import (
    EditGameWideInteractor,
    GameWideReaderInteractor,
)
from shvatka.core.games.interactors import CheckKeyInteractor
from shvatka.core.games.results import resolve_bonus_levels
from shvatka.core.interfaces.clients.file_storage import FileGateway
from shvatka.core.levels.interactors import CreateLevelInteractor, EditLevelInteractor
from shvatka.core.models import dto, enums
from shvatka.core.models.dto import action, hints, scn
from shvatka.core.services.game import add_level, get_game_package, upsert_game
from shvatka.core.services.game_stat import get_typed_keys
from shvatka.core.services.key import KeyProcessor
from shvatka.core.utils import exceptions
from shvatka.core.utils.datetime_utils import tz_utc
from shvatka.core.utils.key_checker_lock import KeyCheckerFactory
from shvatka.core.views.game import InputContainer
from shvatka.infrastructure.db.dao.complex.game import (
    FreeLevelCreatorImpl,
    GameCreatorImpl,
    GamePackagerImpl,
    GameUpserterImpl,
    GameWideEditorImpl,
    LevelScenarioEditorImpl,
)
from shvatka.infrastructure.db.dao.complex.game_play import GamePlayerDaoImpl
from shvatka.infrastructure.db.dao.complex.key_log import TypedKeyGetterImpl
from shvatka.infrastructure.db.dao.holder import HolderDao
from tests.fixtures.game_fixtures import (
    CurrentGameProviderMock,
    add_waivers,
    set_game_started,
)
from tests.fixtures.identity import MockIdentityProvider
from tests.fixtures.scn_fixtures import GUID
from tests.mocks.game_log import GameLogWriterMock
from tests.mocks.game_view import GameViewMock
from tests.mocks.org_notifier import OrgNotifierMock
from tests.mocks.scheduler_mock import SchedulerMock
from tests.mocks.view_sender import ViewSenderMock
from tests.utils.time_key import assert_time_key

GAME_KEY = "SHGAME"
GAME_CONDITIONS: list[dict] = [
    {
        "type": "EFFECTS_KEY",
        "keys": [GAME_KEY],
        "effects": {
            "id": "019d16d6-95f5-7c85-bae6-7a1a84932aff",
            "bonus_minutes": 3,
            "hints": [{"type": "photo", "file_guid": GUID, "caption": "game bonus"}],
        },
    },
]


class MockInputContainer(InputContainer):
    pass


async def bonus_minutes(dao: HolderDao, team: dto.Team, game: dto.Game) -> list[float]:
    events = await dao.events.get_team_events(team, game.id)
    return [e.effects.bonus_minutes for e in events if e.effects.bonus_minutes]


def with_game_conditions(raw: scn.RawGameScenario, conditions: list[dict]) -> scn.RawGameScenario:
    document = copy.deepcopy(raw.scn)
    document[scn.GAME_WIDE_KEY] = {"conditions": conditions}
    return scn.RawGameScenario(scn=document, files=raw.files)


@pytest_asyncio.fixture
async def game_with_game_keys(
    complex_scn: scn.RawGameScenario,
    author: dto.Player,
    dao: HolderDao,
    retort: Retort,
    file_gateway: FileGateway,
) -> dto.FullGame:
    game = await upsert_game(
        with_game_conditions(complex_scn, GAME_CONDITIONS),
        author,
        GameUpserterImpl(dao),
        retort,
        file_gateway,
    )
    await dao.commit()
    return game


@pytest_asyncio.fixture
async def started_game_with_game_keys(
    game_with_game_keys: dto.FullGame,
    gryffindor: dto.Team,
    slytherin: dto.Team,
    author: dto.Player,
    harry: dto.Player,
    ron: dto.Player,
    hermione: dto.Player,
    draco: dto.Player,
    dao: HolderDao,
    dishka_request: AsyncContainer,
) -> dto.FullGame:
    game = await add_waivers(
        game=game_with_game_keys,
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


def build_key_checker(
    game: dto.FullGame,
    dao: HolderDao,
    locker: KeyCheckerFactory,
    scheduler: SchedulerMock,
    view: GameViewMock,
) -> CheckKeyInteractor:
    current_game = CurrentGameProviderMock(game, dao.waiver)
    return CheckKeyInteractor(
        dao=GamePlayerDaoImpl(dao),
        sender=ViewSenderMock(view, OrgNotifierMock(), GameLogWriterMock()),
        locker=locker,
        scheduler=scheduler,
        current_game=current_game,
        key_processor=KeyProcessor(
            dao=GamePlayerDaoImpl(dao), current_game=current_game, locker=locker
        ),
    )


def expected_key(
    text: str,
    type_: enums.KeyType,
    level_number: int,
    player: dto.Player,
    team: dto.Team,
    *,
    is_duplicate: bool = False,
) -> dto.KeyTime:
    return dto.KeyTime(
        text=text,
        type_=type_,
        is_duplicate=is_duplicate,
        at=datetime.now(tz=tz_utc),
        level_number=level_number,
        player=player,
        team=team,
    )


@pytest.mark.asyncio
async def test_game_conditions_are_saved_and_exported(
    game_with_game_keys: dto.FullGame,
    author: dto.Player,
    check_dao: HolderDao,
    retort: Retort,
    file_gateway: FileGateway,
):
    stored = await check_dao.game.get_game_wide(game_with_game_keys.id)
    assert stored.conditions.get_keys() == {GAME_KEY}

    package = await get_game_package(
        game_with_game_keys.id,
        MockIdentityProvider(player=author),
        GamePackagerImpl(check_dao),
        retort,
        file_gateway,
    )

    exported = retort.load(package.scn, scn.FullGameScenario)
    assert exported.game_wide == stored


@pytest.mark.asyncio
async def test_game_key_overlapping_a_level_key_is_refused(
    complex_scn: scn.RawGameScenario,
    author: dto.Player,
    dao: HolderDao,
    retort: Retort,
    file_gateway: FileGateway,
):
    overlapping = copy.deepcopy(GAME_CONDITIONS)
    overlapping[0]["keys"] = ["SHOOT"]  # the win key of the second level
    with pytest.raises(exceptions.ScenarioErrors) as e:
        await upsert_game(
            with_game_conditions(complex_scn, overlapping),
            author,
            GameUpserterImpl(dao),
            retort,
            file_gateway,
        )
    assert [type(error) for error in e.value.errors] == [exceptions.GameConditionsError]


@pytest.mark.asyncio
async def test_game_key_counts_once_per_game(
    started_game_with_game_keys: dto.FullGame,
    author: dto.Player,
    harry: dto.Player,
    gryffindor: dto.Team,
    dao: HolderDao,
    check_dao: HolderDao,
    locker: KeyCheckerFactory,
    scheduler: SchedulerMock,
):
    game = started_game_with_game_keys
    view = GameViewMock()
    check_key = build_key_checker(game, dao, locker, scheduler, view)
    identity = MockIdentityProvider(player=harry, team=gryffindor)

    await check_key(key=GAME_KEY, input_container=MockInputContainer(), identity=identity)

    accepted = expected_key(GAME_KEY, enums.KeyType.game_bonus, 0, harry, gryffindor)
    view.asser_bonus_hint_key_only(
        accepted,
        (hints.PhotoHint(type="photo", file_guid=GUID, caption="game bonus"),),
    )
    assert await bonus_minutes(check_dao, gryffindor, game) == [3]

    # the level goes on as usual, and the game key is no level duplicate
    for key in ("SH123", "SH321"):
        await check_key(key=key, input_container=MockInputContainer(), identity=identity)
    view.effects_key_calls.clear()
    view.assert_send_only_puzzle(gryffindor, game.levels[1])
    # the scheduler mock lives for the whole session: leave nothing in it
    scheduler.assert_one_planned_hint(game.levels[1], gryffindor, 1)

    await check_key(key=GAME_KEY, input_container=MockInputContainer(), identity=identity)

    view.assert_duplicate_key_only(
        expected_key(GAME_KEY, enums.KeyType.game_bonus, 1, harry, gryffindor, is_duplicate=True)
    )
    view.assert_no_unchecked()
    scheduler.assert_no_unchecked()
    assert await bonus_minutes(check_dao, gryffindor, game) == [3]

    keys = await get_typed_keys(
        game=game,
        identity=MockIdentityProvider(player=author),
        dao=TypedKeyGetterImpl(check_dao),
    )
    game_keys = [k for k in keys[gryffindor] if k.text == GAME_KEY]
    assert [(k.level_number, k.is_duplicate) for k in game_keys] == [(0, False), (1, True)]
    assert_time_key(accepted, game_keys[0])


@pytest.mark.asyncio
async def test_game_key_of_one_team_is_not_a_duplicate_for_another(
    started_game_with_game_keys: dto.FullGame,
    harry: dto.Player,
    draco: dto.Player,
    gryffindor: dto.Team,
    slytherin: dto.Team,
    dao: HolderDao,
    locker: KeyCheckerFactory,
    scheduler: SchedulerMock,
):
    view = GameViewMock()
    check_key = build_key_checker(started_game_with_game_keys, dao, locker, scheduler, view)

    await check_key(
        key=GAME_KEY,
        input_container=MockInputContainer(),
        identity=MockIdentityProvider(player=harry, team=gryffindor),
    )
    await check_key(
        key=GAME_KEY,
        input_container=MockInputContainer(),
        identity=MockIdentityProvider(player=draco, team=slytherin),
    )

    assert [key.is_duplicate for key, _ in view.effects_key_calls] == [False, False]
    assert view.duplicate_key_calls == []


@pytest.mark.asyncio
async def test_wrong_key_stays_a_wrong_key_of_the_level(
    started_game_with_game_keys: dto.FullGame,
    harry: dto.Player,
    gryffindor: dto.Team,
    dao: HolderDao,
    locker: KeyCheckerFactory,
    scheduler: SchedulerMock,
):
    game = started_game_with_game_keys
    view = GameViewMock()
    check_key = build_key_checker(game, dao, locker, scheduler, view)
    identity = MockIdentityProvider(player=harry, team=gryffindor)

    await check_key(key="SHWRONG", input_container=MockInputContainer(), identity=identity)
    view.assert_wrong_key_only(expected_key("SHWRONG", enums.KeyType.wrong, 0, harry, gryffindor))
    await check_key(key="SHWRONG", input_container=MockInputContainer(), identity=identity)
    view.assert_duplicate_key_only(
        expected_key("SHWRONG", enums.KeyType.wrong, 0, harry, gryffindor, is_duplicate=True)
    )

    for key in ("SH123", "SH321"):
        await check_key(key=key, input_container=MockInputContainer(), identity=identity)
    view.effects_key_calls.clear()
    view.assert_send_only_puzzle(gryffindor, game.levels[1])
    # the scheduler mock lives for the whole session: leave nothing in it
    scheduler.assert_one_planned_hint(game.levels[1], gryffindor, 1)

    # duplicates of wrong keys are counted per level, as before
    await check_key(key="SHWRONG", input_container=MockInputContainer(), identity=identity)
    view.assert_wrong_key_only(expected_key("SHWRONG", enums.KeyType.wrong, 1, harry, gryffindor))
    view.assert_no_unchecked()
    scheduler.assert_no_unchecked()


TIMER_ONLY_FIRST_LEVEL: list[dict] = [
    {
        "type": "EFFECTS_TIMER",
        "action_time": 10,
        "effects": {"id": "019d16d6-95f5-7c85-bae6-7a1a84932b00", "level_up": True},
    },
]


@pytest_asyncio.fixture
async def started_game_with_timer_only_level(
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
    raw = with_game_conditions(complex_scn, GAME_CONDITIONS)
    # the first level ends only by its timer: it has no key at all
    raw.scn["levels"][0]["conditions"] = copy.deepcopy(TIMER_ONLY_FIRST_LEVEL)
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


@pytest.mark.asyncio
async def test_game_key_counts_on_a_level_without_keys(
    started_game_with_timer_only_level: dto.FullGame,
    harry: dto.Player,
    gryffindor: dto.Team,
    dao: HolderDao,
    check_dao: HolderDao,
    locker: KeyCheckerFactory,
    scheduler: SchedulerMock,
):
    game = started_game_with_timer_only_level
    view = GameViewMock()
    check_key = build_key_checker(game, dao, locker, scheduler, view)
    identity = MockIdentityProvider(player=harry, team=gryffindor)

    await check_key(key=GAME_KEY, input_container=MockInputContainer(), identity=identity)

    view.asser_bonus_hint_key_only(
        expected_key(GAME_KEY, enums.KeyType.game_bonus, 0, harry, gryffindor),
        (hints.PhotoHint(type="photo", file_guid=GUID, caption="game bonus"),),
    )
    assert await bonus_minutes(check_dao, gryffindor, game) == [3]

    await check_key(key=GAME_KEY, input_container=MockInputContainer(), identity=identity)
    view.assert_duplicate_key_only(
        expected_key(GAME_KEY, enums.KeyType.game_bonus, 0, harry, gryffindor, is_duplicate=True)
    )
    view.assert_no_unchecked()
    scheduler.assert_no_unchecked()
    assert await bonus_minutes(check_dao, gryffindor, game) == [3]


@pytest.mark.asyncio
async def test_game_key_bonus_is_marked_and_tied_to_no_level(
    started_game_with_game_keys: dto.FullGame,
    harry: dto.Player,
    gryffindor: dto.Team,
    dao: HolderDao,
    check_dao: HolderDao,
    locker: KeyCheckerFactory,
    scheduler: SchedulerMock,
):
    game = started_game_with_game_keys
    view = GameViewMock()
    check_key = build_key_checker(game, dao, locker, scheduler, view)
    identity = MockIdentityProvider(player=harry, team=gryffindor)

    for key in ("SHBONUS", GAME_KEY):  # a level bonus (10 min) and a game one (3 min)
        await check_key(key=key, input_container=MockInputContainer(), identity=identity)

    bonuses = (await check_dao.events.get_game_bonuses_by_teams(game))[gryffindor.id]
    assert [(b.source, b.key, b.minutes) for b in bonuses] == [
        (BonusSource.key, "SHBONUS", 10),
        (BonusSource.game_key, GAME_KEY, 3),
    ]
    level_times = await check_dao.level_time.get_team_level_times(gryffindor, game)
    resolved = resolve_bonus_levels(level_times, bonuses)
    assert [b.level_number for b in resolved] == [0, None]


def game_wide_of(keys: list[str], effects_id: str) -> scn.GameWideScenario:
    return scn.GameWideScenario(
        conditions=scn.GameConditions(
            [
                action.GameKeyEffectsCondition(
                    keys=tuple(keys),
                    effects=action.Effects(id=uuid.UUID(effects_id), bonus_minutes=2),
                )
            ]
        )
    )


def level_with_condition(
    level: scn.LevelScenario, condition: dict, retort: Retort, name_id: str | None = None
) -> scn.LevelScenario:
    raw = retort.dump(level)
    raw["conditions"].append(condition)
    if name_id is not None:
        raw["id"] = name_id
    return retort.load(raw, scn.LevelScenario)


@pytest.mark.asyncio
async def test_editor_reads_and_saves_game_keys(
    game_with_game_keys: dto.FullGame,
    author: dto.Player,
    dao: HolderDao,
    check_dao: HolderDao,
):
    identity = MockIdentityProvider(player=author)
    reader = GameWideReaderInteractor(dao=GameWideEditorImpl(dao))
    assert (await reader(game_with_game_keys.id, identity)).get_keys() == {GAME_KEY}

    edit = EditGameWideInteractor(dao=GameWideEditorImpl(dao))
    new = game_wide_of(["SHGAMENEW"], "019d16d6-95f5-7c85-bae6-7a1a84932b01")
    await edit(game_with_game_keys.id, new, identity)

    assert await check_dao.game.get_game_wide(game_with_game_keys.id) == new


@pytest.mark.asyncio
async def test_editor_refuses_a_game_key_of_a_level(
    game_with_game_keys: dto.FullGame,
    author: dto.Player,
    dao: HolderDao,
    check_dao: HolderDao,
):
    edit = EditGameWideInteractor(dao=GameWideEditorImpl(dao))
    # SH123 is the win key of the first level
    overlapping = game_wide_of(["SH123"], "019d16d6-95f5-7c85-bae6-7a1a84932b02")

    with pytest.raises(exceptions.GameConditionsError):
        await edit(game_with_game_keys.id, overlapping, MockIdentityProvider(player=author))

    stored = await check_dao.game.get_game_wide(game_with_game_keys.id)
    assert stored.get_keys() == {GAME_KEY}


@pytest.mark.asyncio
async def test_level_edit_refuses_a_game_key(
    game_with_game_keys: dto.FullGame,
    author: dto.Player,
    dao: HolderDao,
    retort: Retort,
):
    level = game_with_game_keys.levels[0]
    edited = level_with_condition(
        level.scenario,
        {
            "type": "EFFECTS_KEY",
            "keys": [GAME_KEY],
            "effects": {"id": "019d16d6-95f5-7c85-bae6-7a1a84932b03", "bonus_minutes": 1},
        },
        retort,
    )
    interactor = EditLevelInteractor(dao=LevelScenarioEditorImpl(dao))

    with pytest.raises(exceptions.GameConditionsError):
        await interactor(level.db_id, edited, MockIdentityProvider(player=author))


@pytest.mark.asyncio
async def test_level_edit_refuses_a_route_to_a_missing_level(
    game_with_game_keys: dto.FullGame,
    author: dto.Player,
    dao: HolderDao,
    retort: Retort,
):
    level = game_with_game_keys.levels[0]
    edited = level_with_condition(
        level.scenario,
        {
            "type": "EFFECTS_KEY",
            "keys": ["SHTONOWHERE"],
            "effects": {
                "id": "019d16d6-95f5-7c85-bae6-7a1a84932b05",
                "level_up": True,
                "next_level": "no-such-level",
            },
        },
        retort,
    )
    interactor = EditLevelInteractor(dao=LevelScenarioEditorImpl(dao))

    with pytest.raises(exceptions.GameError) as error:
        await interactor(level.db_id, edited, MockIdentityProvider(player=author))
    assert "no-such-level" in error.value.notify_user


@pytest.mark.asyncio
async def test_adding_a_level_with_a_game_key_is_refused(
    game_with_game_keys: dto.FullGame,
    author: dto.Player,
    dao: HolderDao,
    retort: Retort,
):
    free_scn = level_with_condition(
        game_with_game_keys.levels[0].scenario,
        {
            "type": "EFFECTS_KEY",
            "keys": [GAME_KEY],
            "effects": {"id": "019d16d6-95f5-7c85-bae6-7a1a84932b04", "bonus_minutes": 1},
        },
        retort,
        name_id="free-with-game-key",
    )
    free = await CreateLevelInteractor(dao=FreeLevelCreatorImpl(dao))(
        free_scn, MockIdentityProvider(player=author)
    )

    with pytest.raises(exceptions.GameConditionsError):
        await add_level(game_with_game_keys, free, author, GameCreatorImpl(dao))
