"""Keys of one team (or of two finishing teams) processed at the same moment."""

import pytest
from dishka import AsyncContainer

from shvatka.core.games.interactors import CheckKeyInteractor
from shvatka.core.games.level_router import LevelRouter
from shvatka.core.models import dto, enums
from shvatka.core.models.enums import GameStatus
from shvatka.core.services.key import KeyProcessor
from shvatka.core.utils import exceptions
from shvatka.core.views.game import GameLogEvent, GameLogType, InputContainer
from shvatka.infrastructure.db.dao.complex.game_play import GamePlayerDaoImpl
from shvatka.infrastructure.db.dao.holder import HolderDao
from tests.fixtures.game_fixtures import CurrentGameProviderMock, level_up
from tests.fixtures.identity import MockIdentityProvider
from tests.mocks.game_log import GameLogWriterMock
from tests.mocks.game_view import GameViewMock
from tests.mocks.org_notifier import OrgNotifierMock
from tests.mocks.scheduler_mock import SchedulerMock
from tests.mocks.view_sender import ViewSenderMock
from tests.utils.concurrency import CommitHeldDao, second_waited_for_first


class MockInputContainer(InputContainer):
    pass


def make_interactor(
    dao: GamePlayerDaoImpl,
    holder: HolderDao,
    game: dto.FullGame,
    scheduler: SchedulerMock,
    log: GameLogWriterMock,
) -> CheckKeyInteractor:
    current_game = CurrentGameProviderMock(game, holder.waiver)
    return CheckKeyInteractor(
        dao=dao,
        sender=ViewSenderMock(GameViewMock(), OrgNotifierMock(), log),
        scheduler=scheduler,
        current_game=current_game,
        key_processor=KeyProcessor(
            dao=dao, current_game=current_game, level_router=LevelRouter(dao, current_game)
        ),
    )


async def type_concurrently(
    dishka: AsyncContainer,
    game: dto.FullGame,
    scheduler: SchedulerMock,
    log: GameLogWriterMock,
    first: tuple[dto.Player, dto.Team, str],
    second: tuple[dto.Player, dto.Team, str],
) -> None:
    async with dishka() as first_request, dishka() as second_request:
        first_holder = await first_request.get(HolderDao)
        second_holder = await second_request.get(HolderDao)
        held = CommitHeldDao(first_holder)
        first_check = make_interactor(held, first_holder, game, scheduler, log)
        second_check = make_interactor(
            GamePlayerDaoImpl(second_holder), second_holder, game, scheduler, log
        )

        player, team, key = first
        first_identity = MockIdentityProvider(player=player, team=team)
        player, team, key2 = second
        second_identity = MockIdentityProvider(player=player, team=team)
        second_waited = await second_waited_for_first(
            held,
            lambda: first_check(
                key=key, identity=first_identity, input_container=MockInputContainer()
            ),
            lambda: second_check(
                key=key2, identity=second_identity, input_container=MockInputContainer()
            ),
        )
    assert second_waited, "the second key was processed before the first one was committed"


@pytest.mark.asyncio
async def test_same_last_key_twice_levels_up_once(
    dishka: AsyncContainer,
    dao: HolderDao,
    check_dao: HolderDao,
    scheduler: SchedulerMock,
    harry: dto.Player,
    hermione: dto.Player,
    gryffindor: dto.Team,
    started_game: dto.FullGame,
):
    game = started_game
    log = GameLogWriterMock()
    await make_interactor(GamePlayerDaoImpl(dao), dao, game, scheduler, log)(
        key="SH123",
        identity=MockIdentityProvider(player=harry, team=gryffindor),
        input_container=MockInputContainer(),
    )

    await type_concurrently(
        dishka,
        game,
        scheduler,
        log,
        first=(harry, gryffindor, "SH321"),
        second=(hermione, gryffindor, "SH321"),
    )

    level_times = await check_dao.level_time.get_team_level_times(gryffindor, game)
    assert [lt.level_number for lt in level_times] == [0, 1]
    last_keys = [k for k in await check_dao.key_time.get_typed_keys(game) if k.text == "SH321"]
    # the second one is checked against the level the first one led to, where it
    # isn't a key at all
    assert sorted((k.level_number, k.type_, k.is_duplicate) for k in last_keys) == [
        (0, enums.KeyType.simple, False),
        (1, enums.KeyType.wrong, False),
    ]


@pytest.mark.asyncio
async def test_two_teams_finishing_at_once_finish_the_game(
    dishka: AsyncContainer,
    dao: HolderDao,
    check_dao: HolderDao,
    scheduler: SchedulerMock,
    harry: dto.Player,
    draco: dto.Player,
    gryffindor: dto.Team,
    slytherin: dto.Team,
    started_game: dto.FullGame,
):
    game = started_game
    for team in (gryffindor, slytherin):
        await level_up(team, game, 1, dao)
    await dao.commit()
    log = GameLogWriterMock()

    await type_concurrently(
        dishka,
        game,
        scheduler,
        log,
        first=(harry, gryffindor, "SHOOT"),
        second=(draco, slytherin, "SHOOT"),
    )

    log.assert_one_event(GameLogEvent(GameLogType.GAME_FINISHED, {"game": game.name}))
    assert (await check_dao.game.get_by_id(game.id)).status == GameStatus.finished


@pytest.mark.asyncio
async def test_key_after_the_finish_is_refused(
    dao: HolderDao,
    check_dao: HolderDao,
    scheduler: SchedulerMock,
    harry: dto.Player,
    gryffindor: dto.Team,
    started_routed_game: dto.FullGame,
):
    game = started_routed_game
    check_key = make_interactor(GamePlayerDaoImpl(dao), dao, game, scheduler, GameLogWriterMock())
    identity = MockIdentityProvider(player=harry, team=gryffindor)
    for key in ("SHTO3", "SH3"):
        await check_key(key=key, identity=identity, input_container=MockInputContainer())

    # on the last level this key leads back to the first one
    with pytest.raises(exceptions.TeamAlreadyFinished):
        await check_key(key="SHTO1", identity=identity, input_container=MockInputContainer())

    level_times = await check_dao.level_time.get_team_level_times(gryffindor, game)
    assert [lt.level_number for lt in level_times] == [0, 2]
    assert level_times[0].finished_at == level_times[1].start_at
    assert level_times[1].finished_at is not None
    assert len(await check_dao.key_time.get_typed_keys(game)) == 2
