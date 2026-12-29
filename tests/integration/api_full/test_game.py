import asyncio
import sys
import typing
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from adaptix import Retort
from aiogram.client.session.base import BaseSession
from aiogram.methods import SendMessage
from dishka import AsyncContainer
from httpx import AsyncClient

from shvatka.api.app.dependencies.auth import AuthProperties
from shvatka.api.games import responses as game_responses
from shvatka.api.shared import responses
from shvatka.common.factory import REQUIRED_GAME_RECIPES
from shvatka.core.interfaces.nursery import Nursery
from shvatka.core.models import dto, enums
from shvatka.core.models.dto import action, hints, scn
from shvatka.core.models.enums import GameStatus
from shvatka.core.models.enums.org_permission import OrgPermission
from shvatka.core.services.game import create_game
from shvatka.core.services.organizers import flip_permission
from shvatka.core.utils.datetime_utils import tz_utc
from shvatka.infrastructure.db import models
from shvatka.infrastructure.db.dao.complex.game import GameCreatorImpl
from shvatka.infrastructure.db.dao.holder import HolderDao
from shvatka.infrastructure.nursery import AsyncioNursery
from tests.fixtures.game_fixtures import level_up
from tests.fixtures.scn_fixtures import GUID, GUID_2


@pytest.mark.asyncio
async def test_active_game(game: dto.FullGame, dao: HolderDao, client: AsyncClient):
    await dao.game.start_waivers(game)
    await dao.commit()
    resp = await client.get("/games/active")
    assert resp.is_success
    resp.read()

    retort = Retort()
    actual = retort.load(resp.json(), responses.Game)
    assert game.id == actual.id
    assert actual.status == GameStatus.getting_waivers


@pytest.mark.asyncio
async def test_games_list(finished_game: dto.FullGame, dao: HolderDao, client: AsyncClient):
    await dao.game.set_completed(finished_game)
    await dao.game.set_number(finished_game, 1)
    await dao.commit()
    resp = await client.get("/games")
    assert resp.is_success
    resp.read()

    retort = Retort()
    actual: responses.Page[responses.Game] = retort.load(
        resp.json(), responses.Page[responses.Game]
    )
    assert len(actual.content) == 1
    game = actual.content[0]
    assert game.id == finished_game.id
    assert game.status == GameStatus.complete


@pytest.mark.asyncio
async def test_game_card(
    finished_game: dto.FullGame,
    dao: HolderDao,
    client: AsyncClient,
    auth: AuthProperties,
    harry: dto.Player,
):
    token = auth.create_user_token(harry)
    await dao.game.set_completed(finished_game)
    await dao.game.set_number(finished_game, 1)
    await dao.commit()
    resp = await client.get(
        f"/games/{finished_game.id}",
        cookies={"Authorization": "Bearer " + token.access_token},
    )
    assert resp.is_success
    resp.read()

    retort = Retort(
        recipe=[
            *REQUIRED_GAME_RECIPES,
        ]
    )
    actual = retort.load(resp.json(), game_responses.FullGame)
    assert actual.id == finished_game.id
    assert actual.status == GameStatus.complete
    assert len(actual.levels) == len(finished_game.levels)
    assert [retort.load(lvl.scenario, scn.LevelScenario) for lvl in actual.levels] == [
        lvl.scenario for lvl in finished_game.levels
    ]


@pytest.mark.skipif(sys.platform == "win32", reason="Does not run on Windows")
@pytest.mark.asyncio
async def test_game_file(
    finished_game: dto.FullGame,
    dao: HolderDao,
    client: AsyncClient,
    auth: AuthProperties,
    harry: dto.Player,
):
    token = auth.create_user_token(harry)
    await dao.game.set_completed(finished_game)
    await dao.game.set_number(finished_game, 1)
    await dao.commit()
    resp = await client.get(
        f"/cdn/games/{finished_game.id}/files/{GUID}",
        cookies={"Authorization": "Bearer " + token.access_token},
    )
    assert resp.is_success
    assert resp.headers.get("X-Accel-Redirect") == f"/protected-files/{GUID}.jpg"


@pytest.mark.asyncio
async def test_game_file_missing_on_disk_not_cached(
    finished_game: dto.FullGame,
    dao: HolderDao,
    client: AsyncClient,
    auth: AuthProperties,
    harry: dto.Player,
):
    token = auth.create_user_token(harry)
    await dao.game.set_completed(finished_game)
    await dao.game.set_number(finished_game, 1)
    await dao.commit()
    # the file is registered in the DB but its physical content is gone
    meta = await dao.file_info.get_by_guid(GUID)
    Path(meta.file_content_link.file_path).unlink(missing_ok=True)
    resp = await client.get(
        f"/cdn/games/{finished_game.id}/files/{GUID}",
        cookies={"Authorization": "Bearer " + token.access_token},
    )
    assert resp.status_code == 404
    assert resp.headers.get("X-Accel-Redirect") is None
    assert resp.headers.get("Cache-Control") == "no-store"


@pytest.mark.asyncio
async def test_game_file_not_accessible(
    finished_game: dto.FullGame,
    dao: HolderDao,
    client: AsyncClient,
    auth: AuthProperties,
    harry: dto.Player,
):
    token = auth.create_user_token(harry)
    await dao.game.set_completed(finished_game)
    await dao.game.set_number(finished_game, 1)
    await dao.commit()
    resp = await client.get(
        f"/cdn/games/{finished_game.id}/files/{GUID_2}",
        cookies={"Authorization": "Bearer " + token.access_token},
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_game_file_game_not_completed(
    game: dto.FullGame,
    dao: HolderDao,
    client: AsyncClient,
    auth: AuthProperties,
    harry: dto.Player,
):
    token = auth.create_user_token(harry)
    resp = await client.get(
        f"/cdn/games/{game.id}/files/{GUID}",
        cookies={"Authorization": "Bearer " + token.access_token},
    )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_game_file_uploaded_not_referenced(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    dao: HolderDao,
):
    # a file uploaded for the game but never referenced by a hint must still be
    # readable by the author (authorization is based on game_files, not scenario).
    game = await create_game(author=author, name="game with unref file", dao=GameCreatorImpl(dao))
    await dao.commit()
    cookies = {"Authorization": "Bearer " + auth.create_user_token(author).access_token}
    up = await client.post(
        f"/cdn/games/{game.id}/files",
        files={"file": ("note.txt", b"hello world", "text/plain")},
        cookies=cookies,
    )
    assert up.status_code == 200, up.text
    guid = up.json()["guid"]
    resp = await client.get(f"/cdn/games/{game.id}/files/{guid}", cookies=cookies)
    assert resp.is_success, resp.text


@pytest.mark.skipif(sys.platform == "win32", reason="Does not run on Windows")
@pytest.mark.asyncio
async def test_game_file_view_scenario_org(
    game: dto.FullGame,
    dao: HolderDao,
    client: AsyncClient,
    auth: AuthProperties,
    harry: dto.Player,
):
    token = auth.create_user_token(harry)
    org = await dao.organizer.add_new(game, harry)
    await dao.commit()
    await flip_permission(game.author, org, OrgPermission.view_scenario, dao.organizer)
    await dao.commit()
    resp = await client.get(
        f"/cdn/games/{game.id}/files/{GUID}",
        cookies={"Authorization": "Bearer " + token.access_token},
    )
    assert resp.is_success
    assert resp.headers.get("X-Accel-Redirect") == f"/protected-files/{GUID}.jpg"


@pytest.mark.asyncio
async def test_game_hints(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    harry: dto.Player,
    gryffindor: dto.Team,
    started_game: dto.FullGame,
    dao: HolderDao,
    check_dao: HolderDao,
):
    await dao.level_time.delete_all()
    level_time = models.LevelTime(
        game_id=started_game.id,
        team_id=gryffindor.id,
        level_number=0,
        start_at=datetime.now(tz=tz_utc) - timedelta(minutes=3),
    )
    dao.level_time._save(level_time)
    await dao.commit()
    token = auth.create_user_token(harry)
    resp = await client.get(
        "/games/running/level/current",
        cookies={"Authorization": "Bearer " + token.access_token},
    )
    assert resp.status_code == 200
    resp_json = resp.json()
    [branch] = resp_json["branches"]
    assert branch["hints"] == [
        {
            "hint": [
                {"link_preview": None, "text": "загадка", "type": "text"},
                {"link_preview": None, "text": "(сложная)", "type": "text"},
            ],
            "time": 0,
        },
        {
            "hint": [
                {
                    "caption": "привет",
                    "file_guid": "a3bc9b96-3bb8-4dbc-b996-ce1015e66e53",
                    "show_caption_above_media": None,
                    "has_spoiler": None,
                    "type": "photo",
                }
            ],
            "time": 2,
        },
    ]
    assert branch["level_number"] == 0
    assert branch["level_time_id"] == level_time.id
    assert resp_json["game_id"] == started_game.id
    assert resp_json["is_finished"] is False
    # the level has four hints (0, 2, 4, 6 min.), two of them are out so far
    assert branch["is_last_hint_shown"] is False


@pytest.mark.asyncio
async def test_game_last_hint_shown(
    client: AsyncClient,
    auth: AuthProperties,
    harry: dto.Player,
    gryffindor: dto.Team,
    started_game: dto.FullGame,
    dao: HolderDao,
):
    await dao.level_time.delete_all()
    level_time = models.LevelTime(
        game_id=started_game.id,
        team_id=gryffindor.id,
        level_number=0,
        # the level's last hint comes out at 6 minutes
        start_at=datetime.now(tz=tz_utc) - timedelta(minutes=7),
    )
    dao.level_time._save(level_time)
    await dao.commit()
    token = auth.create_user_token(harry)

    resp = await client.get(
        "/games/running/level/current",
        cookies={"Authorization": "Bearer " + token.access_token},
    )

    assert resp.status_code == 200
    [branch] = resp.json()["branches"]
    assert [hint["time"] for hint in branch["hints"]] == [0, 2, 4, 6]
    assert branch["is_last_hint_shown"] is True


@pytest.mark.asyncio
async def test_every_open_level_is_shown(
    client: AsyncClient,
    auth: AuthProperties,
    harry: dto.Player,
    gryffindor: dto.Team,
    started_game: dto.FullGame,
    dao: HolderDao,
):
    await dao.level_time.delete_all()
    now = datetime.now(tz=tz_utc)
    branches = [
        await dao.level_time.set_to_level(
            gryffindor, started_game, number, lane=lane, at=now - timedelta(minutes=minutes)
        )
        for number, lane, minutes in ((0, 1, 3), (1, 0, 1))
    ]
    for branch, key in zip(branches, ("SHONE", "SHTWO"), strict=True):
        await dao.key_time.save_key(
            key=key,
            team=gryffindor,
            level_time=branch,
            game=started_game,
            player=harry,
            type_=enums.KeyType.wrong,
            is_duplicate=False,
        )
    await dao.commit()
    cookies = {"Authorization": "Bearer " + auth.create_user_token(harry).access_token}

    current = (await client.get("/games/running/level/current", cookies=cookies)).json()

    assert current["is_finished"] is False
    assert [
        (b["level_time_id"], b["lane"], b["level_number"], [h["time"] for h in b["hints"]])
        for b in current["branches"]
    ] == [(branches[1].id, 0, 1, [0, 1]), (branches[0].id, 1, 0, [0, 2])]
    assert {(key["text"], key["level_time_id"]) for key in current["typed_keys"]} == {
        ("SHONE", branches[0].id),
        ("SHTWO", branches[1].id),
    }


@pytest.mark.asyncio
async def test_game_passed_levels(
    client: AsyncClient,
    auth: AuthProperties,
    harry: dto.Player,
    gryffindor: dto.Team,
    started_game: dto.FullGame,
    dao: HolderDao,
):
    await dao.level_time.delete_all()
    now = datetime.now(tz=tz_utc)
    first = models.LevelTime(
        game_id=started_game.id,
        team_id=gryffindor.id,
        level_number=0,
        start_at=now - timedelta(minutes=5),
        finished_at=now - timedelta(minutes=2),
    )
    second = models.LevelTime(
        game_id=started_game.id,
        team_id=gryffindor.id,
        level_number=1,
        start_at=now - timedelta(minutes=2),
    )
    dao.level_time._save(first)
    dao.level_time._save(second)
    await dao.commit()
    token = auth.create_user_token(harry)

    resp = await client.get(
        "/games/running/level/passed",
        cookies={"Authorization": "Bearer " + token.access_token},
    )

    assert resp.status_code == 200
    resp_json = resp.json()
    assert resp_json["game_id"] == started_game.id
    assert len(resp_json["levels"]) == 1
    passed = resp_json["levels"][0]
    assert passed["level_number"] == 0
    assert passed["level_time_id"] == first.id
    # three minutes on the level: only the hints of 0 and 2 minutes were shown
    assert [hint["time"] for hint in passed["hints"]] == [0, 2]
    assert passed["is_last_hint_shown"] is False


@pytest.mark.asyncio
async def test_finished_team_has_passed_its_last_level(
    client: AsyncClient,
    auth: AuthProperties,
    harry: dto.Player,
    gryffindor: dto.Team,
    started_game: dto.FullGame,
    dao: HolderDao,
):
    await level_up(gryffindor, started_game, 1, dao)
    [last] = (await dao.level_time.get_position(gryffindor, started_game)).branches
    await dao.key_time.save_key(
        key="SHLAST",
        team=gryffindor,
        level_time=last,
        game=started_game,
        player=harry,
        type_=enums.KeyType.simple,
        is_duplicate=False,
    )
    await level_up(gryffindor, started_game, None, dao)
    await dao.commit()
    cookies = {"Authorization": "Bearer " + auth.create_user_token(harry).access_token}

    current = (await client.get("/games/running/level/current", cookies=cookies)).json()
    passed = (await client.get("/games/running/level/passed", cookies=cookies)).json()

    assert current["is_finished"] is True
    assert current["branches"] == []
    assert current["typed_keys"] == []
    assert [level["level_number"] for level in passed["levels"]] == [0, 1]


@pytest.mark.asyncio
async def test_game_file_from_passed_level(
    client: AsyncClient,
    auth: AuthProperties,
    harry: dto.Player,
    gryffindor: dto.Team,
    started_game: dto.FullGame,
    dao: HolderDao,
):
    await dao.level_time.delete_all()
    now = datetime.now(tz=tz_utc)
    dao.level_time._save(
        models.LevelTime(
            game_id=started_game.id,
            team_id=gryffindor.id,
            level_number=0,
            start_at=now - timedelta(minutes=5),
            finished_at=now - timedelta(minutes=2),
        )
    )
    dao.level_time._save(
        models.LevelTime(
            game_id=started_game.id,
            team_id=gryffindor.id,
            level_number=1,
            start_at=now - timedelta(minutes=2),
        )
    )
    await dao.commit()
    token = auth.create_user_token(harry)

    resp = await client.get(
        f"/cdn/games/{started_game.id}/files/{GUID}",
        cookies={"Authorization": "Bearer " + token.access_token},
    )

    assert resp.is_success, resp.text


@pytest.mark.asyncio
async def test_post_wrong_key(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    harry: dto.Player,
    gryffindor: dto.Team,
    started_game: dto.FullGame,
    dao: HolderDao,
    check_dao: HolderDao,
):
    token = auth.create_user_token(harry)
    resp = await client.post(
        "/games/running/key",
        json={"text": "SHWRONG"},
        cookies={"Authorization": "Bearer " + token.access_token},
    )
    assert resp.status_code == 200
    resp_json = resp.json()
    assert resp_json["text"] == "SHWRONG"
    assert resp_json["effects"] == []
    assert resp_json["at"] is not None
    assert resp_json["game_finished"] is False
    assert resp_json["is_duplicate"] is False
    assert resp_json["wrong"] is True


@pytest.mark.asyncio
async def test_typed_key_is_shown_in_telegram_after_the_answer(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    harry: dto.Player,
    gryffindor: dto.Team,
    started_game: dto.FullGame,
    dao: HolderDao,
    dishka: AsyncContainer,
    bot_session: BaseSession,
):
    token = auth.create_user_token(harry)

    resp = await client.post(
        "/games/running/key",
        json={"text": "SHWRONG"},
        cookies={"Authorization": "Bearer " + token.access_token},
    )
    assert resp.status_code == 200

    await _wait_for_bot_delivery(dishka)

    sent = _sent_messages(bot_session)
    assert len(sent) == 1
    assert sent[0].chat_id == gryffindor.get_chat_id()
    assert "SHWRONG" in sent[0].text


async def _wait_for_bot_delivery(dishka: AsyncContainer) -> None:
    nursery = typing.cast(AsyncioNursery, await dishka.get(Nursery))
    await asyncio.gather(*list(nursery.tasks))


def _sent_messages(bot_session: BaseSession) -> list[SendMessage]:
    session = typing.cast(MagicMock, bot_session)
    return [
        arg
        for call in session.await_args_list
        for arg in list(call.args) + list(call.kwargs.values())
        if isinstance(arg, SendMessage)
    ]


@pytest.mark.asyncio
async def test_post_bonus_hint_key(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    harry: dto.Player,
    gryffindor: dto.Team,
    started_game: dto.FullGame,
    dao: HolderDao,
    check_dao: HolderDao,
):
    token = auth.create_user_token(harry)
    resp = await client.post(
        "/games/running/key",
        json={"text": "SHBONUSHINT"},
        cookies={"Authorization": "Bearer " + token.access_token},
    )
    assert resp.status_code == 200
    resp_json = resp.json()
    assert resp_json["text"] == "SHBONUSHINT"
    assert resp_json["effects"] == [
        {
            "id": "019d16d6-e501-77fd-af89-50893a58b8f5",
            "bonus_minutes": 0.0,
            "hints_": [
                {"latitude": 55.579282598950165, "longitude": 37.910306366539395, "type": "gps"},
                {"link_preview": None, "text": "this is bonus hint", "type": "text"},
            ],
            "level_up": False,
            "next_level": None,
        }
    ]
    assert resp_json["at"] is not None
    assert resp_json["game_finished"] is False
    assert resp_json["is_duplicate"] is False
    assert resp_json["wrong"] is False
    assert resp_json["level_number"] is None


@pytest.mark.asyncio
async def test_key_says_which_of_the_open_levels_took_it(
    client: AsyncClient,
    auth: AuthProperties,
    harry: dto.Player,
    gryffindor: dto.Team,
    started_game: dto.FullGame,
    dao: HolderDao,
):
    await dao.level_time.set_to_level(gryffindor, started_game, 1, lane=1)
    await dao.commit()
    cookies = {"Authorization": "Bearer " + auth.create_user_token(harry).access_token}

    resp = await client.post("/games/running/key", json={"text": "SHBONUSHINT"}, cookies=cookies)

    assert resp.json()["level_number"] == 0


@pytest.mark.asyncio
async def test_game_stat_bonuses(
    finished_game: dto.FullGame,
    gryffindor: dto.Team,
    dao: HolderDao,
    client: AsyncClient,
    auth: AuthProperties,
    harry: dto.Player,
):
    token = auth.create_user_token(harry)
    await dao.game.set_completed(finished_game)
    await dao.game.set_number(finished_game, 1)
    level_times = [
        lt
        for lt in await dao.level_time.get_game_level_times(finished_game)
        if lt.team.id == gryffindor.id
    ]
    first_level = next(lt for lt in level_times if lt.level_number == 0)
    second_level = next(lt for lt in level_times if lt.level_number == 1)
    await dao.events.save_event(
        team=gryffindor,
        game=finished_game,
        level_time=first_level,
        effects=action.Effects(
            id=uuid4(),
            bonus_minutes=5.0,
            hints_=[hints.TextHint(text="bonus hint")],
        ),
        at=first_level.start_at + timedelta(seconds=1),
    )
    await dao.events.save_event(
        team=gryffindor,
        game=finished_game,
        level_time=second_level,
        effects=action.Effects(
            id=uuid4(),
            bonus_minutes=-3.0,
            level_up=True,
            next_level=[finished_game.levels[0].name_id],
        ),
        at=second_level.start_at + timedelta(seconds=1),
    )
    # an event with no bonus must not show up in the response
    await dao.events.save_event(
        team=gryffindor,
        game=finished_game,
        level_time=second_level,
        effects=action.Effects(id=uuid4(), level_up=True),
        at=second_level.start_at + timedelta(seconds=2),
    )
    await dao.commit()

    resp = await client.get(
        f"/games/{finished_game.id}/stat",
        cookies={"Authorization": "Bearer " + token.access_token},
    )
    assert resp.status_code == 200, resp.text
    bonuses = resp.json()["bonuses"]
    assert list(bonuses) == [str(gryffindor.id)]
    team_bonuses = bonuses[str(gryffindor.id)]
    assert [(b["effects"]["bonus_minutes"], b["level_number"]) for b in team_bonuses] == [
        (5.0, 0),
        (-3.0, 1),
    ]
    assert {b["source"] for b in team_bonuses} == {"unknown"}
    assert team_bonuses[0]["level_time_id"] == first_level.id
    assert team_bonuses[1]["level_time_id"] == second_level.id
    # the whole effects come through, not just the minutes
    assert team_bonuses[0]["effects"]["hints_"] == [
        {"type": "text", "text": "bonus hint", "link_preview": None}
    ]
    assert team_bonuses[0]["effects"]["level_up"] is False
    # next_level stays a name_id here: results already expose level name_ids,
    # so there is nothing to hide and no level mapping to load
    assert team_bonuses[1]["effects"]["next_level"] == [finished_game.levels[0].name_id]


@pytest.mark.asyncio
async def test_game_stat_without_bonuses(
    finished_game: dto.FullGame,
    dao: HolderDao,
    client: AsyncClient,
    auth: AuthProperties,
    harry: dto.Player,
):
    token = auth.create_user_token(harry)
    await dao.game.set_completed(finished_game)
    await dao.game.set_number(finished_game, 1)
    await dao.commit()
    resp = await client.get(
        f"/games/{finished_game.id}/stat",
        cookies={"Authorization": "Bearer " + token.access_token},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["bonuses"] == {}
    for level_times in resp.json()["level_times"].values():
        assert [lt["level_number"] for lt in level_times] == [0, 1]
        assert level_times[0]["finished_at"] == level_times[1]["start_at"]
        assert level_times[1]["finished_at"] is not None
