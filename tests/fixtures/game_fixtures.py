import asyncio
import typing
import uuid
from dataclasses import dataclass
from datetime import datetime

import pytest_asyncio
from adaptix import Retort
from dishka import AsyncContainer

from shvatka.core.games.level_router import LevelRouter
from shvatka.core.interfaces.clients.file_storage import FileGateway
from shvatka.core.interfaces.current_game import CurrentGameProvider
from shvatka.core.interfaces.dal.waiver import GameWaiversGetter
from shvatka.core.models import dto
from shvatka.core.models.dto import action
from shvatka.core.models.dto.scn.game import RawGameScenario
from shvatka.core.models.enums.played import Played
from shvatka.core.players.player import join_team
from shvatka.core.services.game import start_waivers, upsert_game
from shvatka.core.services.key import KeyProcessor
from shvatka.core.utils.datetime_utils import tz_utc
from shvatka.core.waiver.adapters import WaiverVoteAdder
from shvatka.core.waiver.services import add_vote, approve_waivers, get_all_played
from shvatka.infrastructure.db.dao.complex.game import GameUpserterImpl
from shvatka.infrastructure.db.dao.complex.game_play import GamePlayerDaoImpl
from shvatka.infrastructure.db.dao.complex.waiver import WaiverApproverImpl
from shvatka.infrastructure.db.dao.holder import HolderDao


def leave_for(game: dto.FullGame, level_number: int | None) -> action.Effects:
    next_level = [] if level_number is None else [game.levels[level_number].name_id]
    return action.Effects(id=uuid.uuid4(), level_up=True, next_level=next_level)


async def level_up(
    team: dto.Team, game: dto.FullGame, next_level_number: int | None, dao: HolderDao
) -> None:
    [level_time] = (await dao.level_time.get_position(team, game)).branches
    await LevelRouter(GamePlayerDaoImpl(dao), CurrentGameProviderMock(game))(
        team, level_time, leave_for(game, next_level_number), at=datetime.now(tz_utc)
    )


@pytest_asyncio.fixture
async def game(
    complex_scn: RawGameScenario,
    author: dto.Player,
    dao: HolderDao,
    retort: Retort,
    file_gateway: FileGateway,
) -> dto.FullGame:
    game = await upsert_game(
        complex_scn,
        author,
        GameUpserterImpl(dao),
        retort,
        file_gateway,
    )
    await dao.commit()
    return game


@pytest_asyncio.fixture
async def game_with_waivers(
    game: dto.FullGame,
    gryffindor: dto.Team,
    slytherin: dto.Team,
    author: dto.Player,
    harry: dto.Player,
    ron: dto.Player,
    hermione: dto.Player,
    draco: dto.Player,
    dao: HolderDao,
    dishka_request: AsyncContainer,
):
    return await add_waivers(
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


@pytest_asyncio.fixture
async def started_game(
    game_with_waivers: dto.FullGame,
    gryffindor: dto.Team,
    slytherin: dto.Team,
    dao: HolderDao,
) -> dto.FullGame:
    return await set_game_started(game_with_waivers, [gryffindor, slytherin], dao)


@pytest_asyncio.fixture
async def finished_game(
    started_game: dto.FullGame,
    gryffindor: dto.Team,
    slytherin: dto.Team,
    harry: dto.Player,
    ron: dto.Player,
    hermione: dto.Player,
    draco: dto.Player,
    dao: HolderDao,
) -> dto.FullGame:
    game = started_game
    current_game = CurrentGameProviderMock(game, dao.waiver)
    key_processor = KeyProcessor(
        dao=GamePlayerDaoImpl(dao),
        current_game=current_game,
        level_router=LevelRouter(GamePlayerDaoImpl(dao), current_game),
    )
    await key_processor.submit_key(
        key="SHWRONG",
        player=ron,
        team=gryffindor,
        now=datetime.now(tz_utc),
    )
    await key_processor.submit_key(
        key="SH123",
        team=gryffindor,
        player=harry,
        now=datetime.now(tz_utc),
    )
    await key_processor.submit_key(
        key="SH123",
        team=slytherin,
        player=draco,
        now=datetime.now(tz_utc),
    )
    await key_processor.submit_key(
        key="SH123",
        team=gryffindor,
        player=hermione,
        now=datetime.now(tz_utc),
    )
    await key_processor.submit_key(
        key="SH321",
        team=slytherin,
        player=draco,
        now=datetime.now(tz_utc),
    )
    await level_up(slytherin, game, 1, dao)
    await asyncio.sleep(0.1)
    await key_processor.submit_key(
        key="SH123",
        team=gryffindor,
        player=ron,
        now=datetime.now(tz_utc),
    )
    await level_up(gryffindor, game, 1, dao)
    await asyncio.sleep(0.2)
    await key_processor.submit_key(
        key="SHOOT",
        team=gryffindor,
        player=hermione,
        now=datetime.now(tz_utc),
    )
    await asyncio.sleep(0.1)
    await key_processor.submit_key(
        key="SHOOT",
        team=slytherin,
        player=draco,
        now=datetime.now(tz_utc),
    )
    await dao.game.set_finished(game)
    await dao.commit()

    return game


@pytest_asyncio.fixture
async def routed_game(
    author: dto.Player,
    routed_scn: RawGameScenario,
    dao: HolderDao,
    file_gateway: FileGateway,
    retort: Retort,
):
    game = await upsert_game(routed_scn, author, GameUpserterImpl(dao), retort, file_gateway)
    await dao.commit()
    await dao.game.set_start_at(game, datetime.fromisoformat("2025-04-12T16:00:00Z"))
    await dao.commit()
    return game


@pytest_asyncio.fixture
async def routed_game_with_waivers(
    routed_game: dto.FullGame,
    gryffindor: dto.Team,
    slytherin: dto.Team,
    author: dto.Player,
    harry: dto.Player,
    ron: dto.Player,
    hermione: dto.Player,
    draco: dto.Player,
    dao: HolderDao,
    dishka_request: AsyncContainer,
):
    return await add_waivers(
        game=routed_game,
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


@pytest_asyncio.fixture
async def started_routed_game(
    routed_game_with_waivers: dto.FullGame,
    gryffindor: dto.Team,
    slytherin: dto.Team,
    dao: HolderDao,
) -> dto.FullGame:
    return await set_game_started(routed_game_with_waivers, [gryffindor, slytherin], dao)


@pytest_asyncio.fixture
async def finished_routed_game(
    started_routed_game: dto.FullGame,
    gryffindor: dto.Team,
    slytherin: dto.Team,
    harry: dto.Player,
    ron: dto.Player,
    hermione: dto.Player,
    draco: dto.Player,
    dao: HolderDao,
) -> dto.FullGame:
    game = started_routed_game
    current_game = CurrentGameProviderMock(game, dao.waiver)
    key_processor = KeyProcessor(
        dao=GamePlayerDaoImpl(dao),
        current_game=current_game,
        level_router=LevelRouter(GamePlayerDaoImpl(dao), current_game),
    )
    await key_processor.submit_key(
        key="SHWRONG",
        player=ron,
        team=gryffindor,
        now=datetime.now(tz_utc),
    )
    await key_processor.submit_key(
        key="SHTO3",
        player=hermione,
        team=gryffindor,
        now=datetime.now(tz_utc),
    )
    await key_processor.submit_key(
        key="SHTO3",
        player=draco,
        team=slytherin,
        now=datetime.now(tz_utc),
    )
    await key_processor.submit_key(
        key="SHTO1",
        player=ron,
        team=gryffindor,
        now=datetime.now(tz_utc),
    )
    await key_processor.submit_key(
        key="SHTO3",
        player=harry,
        team=gryffindor,
        now=datetime.now(tz_utc),
    )
    await key_processor.submit_key(
        key="SH3",
        player=hermione,
        team=gryffindor,
        now=datetime.now(tz_utc),
    )
    await key_processor.submit_key(
        key="SH3",
        player=draco,
        team=slytherin,
        now=datetime.now(tz_utc),
    )
    await dao.game.set_finished(game)
    await dao.commit()

    return game


async def add_waivers(
    game: dto.FullGame,
    gryffindor: dto.Team,
    slytherin: dto.Team,
    author: dto.Player,
    harry: dto.Player,
    ron: dto.Player,
    hermione: dto.Player,
    draco: dto.Player,
    dao: HolderDao,
    request_dishka: AsyncContainer,
) -> dto.FullGame:
    await join_team(hermione, gryffindor, harry, dao.team_player)
    await dao.commit()
    await join_team(ron, gryffindor, harry, dao.team_player)
    await dao.commit()

    await start_waivers(game, author, dao.game)
    await dao.commit()
    waiver_vote_adder = await request_dishka.get(WaiverVoteAdder)
    await add_vote(game, gryffindor, harry, Played.yes, waiver_vote_adder)
    await add_vote(game, gryffindor, hermione, Played.yes, waiver_vote_adder)
    await add_vote(game, gryffindor, ron, Played.no, waiver_vote_adder)
    await add_vote(game, slytherin, draco, Played.yes, waiver_vote_adder)

    await approve_waivers(game, gryffindor, harry, WaiverApproverImpl(dao))
    await approve_waivers(game, slytherin, draco, WaiverApproverImpl(dao))
    return game


async def set_game_started(
    game: dto.FullGame, teams: list[dto.Team], dao: HolderDao
) -> dto.FullGame:
    await dao.game.set_started(game)
    await dao.game.set_start_at(game, datetime.now(tz=tz_utc))
    for team in teams:
        await dao.level_time.set_to_level(team=team, game=game, level_number=0)
    await dao.commit()
    return game


@dataclass
class CurrentGameProviderMock(CurrentGameProvider):
    game: dto.FullGame
    waiver_getter: GameWaiversGetter | None = None

    async def get_full_game(self) -> dto.FullGame | None:
        return self.game

    async def get_game(self) -> dto.Game | None:
        return self.game

    async def get_waivers(self) -> dict[dto.Team, typing.Iterable[dto.VotedPlayer]]:
        if self.waiver_getter is None:
            return {}
        return await get_all_played(self.game, self.waiver_getter)

    async def get_team_waivers_by_team(self, team: dto.Team) -> typing.Iterable[dto.VotedPlayer]:
        if self.waiver_getter is None:
            return []
        return await self.waiver_getter.get_played(self.game, team)
