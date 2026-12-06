from copy import deepcopy
from datetime import datetime, timedelta

import pytest
from adaptix import Retort
from httpx import AsyncClient

from shvatka.api.app.dependencies.auth import AuthProperties
from shvatka.api.games import responses
from shvatka.core.models import dto
from shvatka.core.models.enums import GameStatus
from shvatka.core.services.game import create_game
from shvatka.core.utils.datetime_utils import tz_utc
from shvatka.infrastructure.db.dao.complex.game import GameCreatorImpl
from shvatka.infrastructure.db.dao.holder import HolderDao
from tests.fixtures.scn_fixtures import GUID

# Scenario body for PUT /games/my/{id}/scenario — snake_case (same casing in and out).
SNAKE_SCENARIO: dict = {
    "name": "scenario via api",
    "__model_version__": 1,
    "files": [],
    "levels": [
        {
            "id": "first",
            "__model_version__": 1,
            "conditions": [{"type": "WIN_KEY", "keys": ["SH123", "SH321"]}],
            "time_hints": [
                {"time": 0, "hint": [{"type": "text", "text": "загадка"}]},
                {"time": 5, "hint": [{"type": "text", "text": "подсказка"}]},
            ],
        },
        {
            "id": "second",
            "__model_version__": 1,
            "conditions": [{"type": "WIN_KEY", "keys": ["SHOOT"]}],
            "time_hints": [
                {"time": 0, "hint": [{"type": "text", "text": "загадка два"}]},
            ],
        },
    ],
}


def auth_cookies(auth: AuthProperties, player: dto.Player) -> dict[str, str]:
    token = auth.create_user_token(player)
    return {"Authorization": "Bearer " + token.access_token}


@pytest.mark.asyncio
async def test_create_my_game(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    dao: HolderDao,
):
    resp = await client.post(
        "/games/my",
        json={"name": "my brand new game"},
        cookies=auth_cookies(auth, author),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["name"] == "my brand new game"
    assert body["status"] == GameStatus.underconstruction.value
    stored = await dao.game.get_by_id(body["id"], author)
    assert stored.name == "my brand new game"


@pytest.mark.asyncio
async def test_my_games_list(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    dao: HolderDao,
):
    game = await create_game(author=author, name="draft for list", dao=GameCreatorImpl(dao))
    await dao.commit()
    resp = await client.get("/games/my", cookies=auth_cookies(auth, author))
    assert resp.status_code == 200, resp.text
    ids = [g["id"] for g in resp.json()["content"]]
    assert game.id in ids


@pytest.mark.asyncio
async def test_my_game_full(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    game: dto.FullGame,
):
    resp = await client.get(f"/games/my/{game.id}", cookies=auth_cookies(auth, author))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["id"] == game.id
    assert len(body["levels"]) == len(game.levels)
    # the `game` fixture references one file (deduplicated across hints)
    assert body["files"] == [
        {
            "guid": GUID,
            "original_filename": "hint2",
            "extension": ".jpg",
            "content_type": "photo",
            "mime_type": "text/plain",
        }
    ]


@pytest.mark.asyncio
async def test_scenario_files_round_trip(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    dao: HolderDao,
):
    game = await create_game(author=author, name="draft with file ref", dao=GameCreatorImpl(dao))
    await dao.commit()
    cookies = auth_cookies(auth, author)
    # upload a file and reference it from a hint
    up = await client.post(
        f"/cdn/games/{game.id}/files",
        files={"file": ("pic.png", b"\x89PNG\r\n\x1a\n binary", "image/png")},
        cookies=cookies,
    )
    assert up.status_code == 200, up.text
    f = up.json()
    scenario = {
        "name": "with files",
        "__model_version__": 1,
        "files": [
            {
                "guid": f["guid"],
                "original_filename": f["original_filename"],
                "extension": f["extension"],
            }
        ],
        "levels": [
            {
                "id": "first",
                "__model_version__": 1,
                "conditions": [{"type": "WIN_KEY", "keys": ["SH123"]}],
                "time_hints": [
                    {
                        "time": 0,
                        "hint": [{"type": "photo", "file_guid": f["guid"], "caption": "pic"}],
                    }
                ],
            }
        ],
    }
    expected_files = [
        {
            "guid": f["guid"],
            "original_filename": f["original_filename"],
            "extension": f["extension"],
            "content_type": f["content_type"],
            "mime_type": f["mime_type"],
        }
    ]
    put = await client.put(f"/games/my/{game.id}/scenario", json=scenario, cookies=cookies)
    assert put.status_code == 200, put.text
    assert put.json()["files"] == expected_files
    # and the GET reflects the same files section
    got = await client.get(f"/games/my/{game.id}", cookies=cookies)
    assert got.status_code == 200, got.text
    assert got.json()["files"] == expected_files


@pytest.mark.asyncio
async def test_photo_hint_spoiler_round_trip(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    dao: HolderDao,
):
    game = await create_game(author=author, name="draft with spoiler", dao=GameCreatorImpl(dao))
    await dao.commit()
    cookies = auth_cookies(auth, author)
    up = await client.post(
        f"/cdn/games/{game.id}/files",
        files={"file": ("pic.png", b"\x89PNG\r\n\x1a\n binary", "image/png")},
        cookies=cookies,
    )
    assert up.status_code == 200, up.text
    f = up.json()
    scenario = {
        "name": "with spoiler",
        "__model_version__": 1,
        "files": [
            {
                "guid": f["guid"],
                "original_filename": f["original_filename"],
                "extension": f["extension"],
            }
        ],
        "levels": [
            {
                "id": "first",
                "__model_version__": 1,
                "conditions": [{"type": "WIN_KEY", "keys": ["SH123"]}],
                "time_hints": [
                    {
                        "time": 0,
                        "hint": [
                            {
                                "type": "photo",
                                "file_guid": f["guid"],
                                "caption": "pic",
                                "has_spoiler": True,
                            }
                        ],
                    }
                ],
            }
        ],
    }
    put = await client.put(f"/games/my/{game.id}/scenario", json=scenario, cookies=cookies)
    assert put.status_code == 200, put.text

    got = await client.get(f"/games/my/{game.id}", cookies=cookies)
    assert got.status_code == 200, got.text
    hint = got.json()["levels"][0]["scenario"]["time_hints"][0]["hint"][0]
    assert hint["has_spoiler"] is True
    stored = await dao.game.get_full(game.id)
    assert stored.levels[0].scenario.time_hints[0].hint[0].has_spoiler is True


@pytest.mark.asyncio
async def test_change_scenario(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    dao: HolderDao,
    retort: Retort,
):
    game = await create_game(author=author, name="draft to fill", dao=GameCreatorImpl(dao))
    await dao.commit()
    resp = await client.put(
        f"/games/my/{game.id}/scenario",
        json=SNAKE_SCENARIO,
        cookies=auth_cookies(auth, author),
    )
    assert resp.status_code == 200, resp.text
    actual = retort.load(resp.json(), responses.FullGame)
    assert actual.id == game.id
    assert actual.name == SNAKE_SCENARIO["name"]
    assert len(actual.levels) == len(SNAKE_SCENARIO["levels"])
    # response scenario must be the same snake_case shape that was sent in
    assert "time_hints" in actual.levels[0].scenario
    stored = await dao.game.get_full(game.id)
    assert stored.name == SNAKE_SCENARIO["name"]
    assert len(stored.levels) == len(SNAKE_SCENARIO["levels"])


@pytest.mark.asyncio
async def test_rename_game(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    dao: HolderDao,
    check_dao: HolderDao,
):
    game = await create_game(author=author, name="draft to rename", dao=GameCreatorImpl(dao))
    await dao.commit()
    resp = await client.put(
        f"/games/my/{game.id}/name",
        json={"name": "  переименованная игра  "},
        cookies=auth_cookies(auth, author),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["name"] == "переименованная игра"
    stored = await check_dao.game.get_by_id(game.id, author)
    assert stored.name == "переименованная игра"


@pytest.mark.asyncio
async def test_rename_game_without_a_scenario(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    check_dao: HolderDao,
):
    cookies = auth_cookies(auth, author)
    created = await client.post("/games/my", json={"name": "typo in the name"}, cookies=cookies)
    assert created.status_code == 200, created.text
    game_id = created.json()["id"]

    resp = await client.put(
        f"/games/my/{game_id}/name",
        json={"name": "no typo in the name"},
        cookies=cookies,
    )
    assert resp.status_code == 200, resp.text
    stored = await check_dao.game.get_by_id(game_id, author)
    assert stored.name == "no typo in the name"


@pytest.mark.asyncio
async def test_rename_game_to_a_taken_name_forbidden(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    dao: HolderDao,
    check_dao: HolderDao,
):
    occupied = await create_game(author=author, name="name already used", dao=GameCreatorImpl(dao))
    await dao.commit()
    game = await create_game(
        author=author, name="draft wanting that name", dao=GameCreatorImpl(dao)
    )
    await dao.commit()
    resp = await client.put(
        f"/games/my/{game.id}/name",
        json={"name": occupied.name},
        cookies=auth_cookies(auth, author),
    )
    assert resp.status_code == 422, resp.text
    assert resp.json()["type"] == "CantEditGame"
    stored = await check_dao.game.get_by_id(game.id, author)
    assert stored.name == "draft wanting that name"


@pytest.mark.asyncio
async def test_rename_game_to_an_empty_name_forbidden(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    dao: HolderDao,
    check_dao: HolderDao,
):
    game = await create_game(
        author=author, name="draft keeping its name", dao=GameCreatorImpl(dao)
    )
    await dao.commit()
    resp = await client.put(
        f"/games/my/{game.id}/name",
        json={"name": "   "},
        cookies=auth_cookies(auth, author),
    )
    assert resp.status_code == 422, resp.text
    stored = await check_dao.game.get_by_id(game.id, author)
    assert stored.name == "draft keeping its name"


@pytest.mark.asyncio
async def test_rename_foreign_game_forbidden(
    client: AsyncClient,
    auth: AuthProperties,
    harry: dto.Player,
    game: dto.FullGame,
    check_dao: HolderDao,
):
    # harry is not the author of `game`
    resp = await client.put(
        f"/games/my/{game.id}/name",
        json={"name": "hacked"},
        cookies=auth_cookies(auth, harry),
    )
    assert resp.status_code == 422, resp.text
    assert resp.json()["type"] == "GameHasAnotherAuthor"
    stored = await check_dao.game.get_by_id(game.id)
    assert stored.name == game.name


@pytest.mark.asyncio
async def test_change_start_at(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    dao: HolderDao,
):
    game = await create_game(author=author, name="draft to schedule", dao=GameCreatorImpl(dao))
    await dao.commit()
    start_at = datetime.now(tz=tz_utc) + timedelta(days=1)
    resp = await client.put(
        f"/games/my/{game.id}/start_at",
        json={"start_at": start_at.isoformat()},
        cookies=auth_cookies(auth, author),
    )
    assert resp.status_code == 200, resp.text
    stored = await dao.game.get_by_id(game.id, author)
    assert stored.start_at is not None
    assert stored.start_at.astimezone(tz_utc) == start_at

    resp = await client.put(
        f"/games/my/{game.id}/start_at",
        json={"start_at": None},
        cookies=auth_cookies(auth, author),
    )
    assert resp.status_code == 200, resp.text
    stored = await dao.game.get_by_id(game.id, author)
    assert stored.start_at is None


@pytest.mark.asyncio
async def test_change_status(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    dao: HolderDao,
):
    game = await create_game(author=author, name="draft to publish", dao=GameCreatorImpl(dao))
    await dao.commit()
    resp = await client.put(
        f"/games/my/{game.id}/status",
        json={"status": GameStatus.getting_waivers.value},
        cookies=auth_cookies(auth, author),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == GameStatus.getting_waivers.value
    stored = await dao.game.get_by_id(game.id, author)
    assert stored.status == GameStatus.getting_waivers


@pytest.mark.asyncio
async def test_upload_game_file(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    dao: HolderDao,
):
    game = await create_game(author=author, name="draft with files", dao=GameCreatorImpl(dao))
    await dao.commit()
    resp = await client.post(
        f"/cdn/games/{game.id}/files",
        files={"file": ("note.txt", b"hello world", "text/plain")},
        cookies=auth_cookies(auth, author),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["guid"]
    assert body["original_filename"] == "note"
    assert body["extension"] == ".txt"
    stored = await dao.file_info.get_by_guid(body["guid"])
    assert stored.author_id == author.id


@pytest.mark.asyncio
async def test_rename_game_file(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    dao: HolderDao,
):
    game = await create_game(author=author, name="draft rename file", dao=GameCreatorImpl(dao))
    await dao.commit()
    cookies = auth_cookies(auth, author)
    up = await client.post(
        f"/cdn/games/{game.id}/files",
        files={"file": ("note.txt", b"hello world", "text/plain")},
        cookies=cookies,
    )
    assert up.status_code == 200, up.text
    guid = up.json()["guid"]

    resp = await client.patch(
        f"/cdn/games/{game.id}/files/{guid}",
        json={"filename": "renamed"},
        cookies=cookies,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["guid"] == guid
    assert resp.json()["original_filename"] == "renamed"
    # extension is preserved, only the display name changes
    assert resp.json()["extension"] == ".txt"
    stored = await dao.file_info.get_by_guid(guid)
    assert stored.original_filename == "renamed"


@pytest.mark.asyncio
async def test_rename_foreign_game_file_forbidden(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    harry: dto.Player,
    dao: HolderDao,
):
    game = await create_game(
        author=author, name="draft rename forbidden", dao=GameCreatorImpl(dao)
    )
    await dao.commit()
    up = await client.post(
        f"/cdn/games/{game.id}/files",
        files={"file": ("note.txt", b"hello world", "text/plain")},
        cookies=auth_cookies(auth, author),
    )
    assert up.status_code == 200, up.text
    guid = up.json()["guid"]
    # harry is not the author of `game`
    resp = await client.patch(
        f"/cdn/games/{game.id}/files/{guid}",
        json={"filename": "hacked"},
        cookies=auth_cookies(auth, harry),
    )
    assert resp.status_code == 422, resp.text


@pytest.mark.asyncio
async def test_rename_file_not_in_game(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    dao: HolderDao,
):
    game = await create_game(author=author, name="draft rename missing", dao=GameCreatorImpl(dao))
    await dao.commit()
    resp = await client.patch(
        f"/cdn/games/{game.id}/files/00000000-0000-0000-0000-000000000000",
        json={"filename": "renamed"},
        cookies=auth_cookies(auth, author),
    )
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_uploaded_file_listed_without_reference(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    dao: HolderDao,
):
    game = await create_game(author=author, name="draft unref file", dao=GameCreatorImpl(dao))
    await dao.commit()
    cookies = auth_cookies(auth, author)
    # upload a file for the game but never reference it from any level
    up = await client.post(
        f"/cdn/games/{game.id}/files",
        files={"file": ("note.txt", b"hello world", "text/plain")},
        cookies=cookies,
    )
    assert up.status_code == 200, up.text
    guid = up.json()["guid"]
    # it must still appear in the files section (game_files is the source of truth)
    got = await client.get(f"/games/my/{game.id}", cookies=cookies)
    assert got.status_code == 200, got.text
    assert guid in [item["guid"] for item in got.json()["files"]]


@pytest.mark.asyncio
async def test_change_scenario_foreign_game_forbidden(
    client: AsyncClient,
    auth: AuthProperties,
    harry: dto.Player,
    game: dto.FullGame,
):
    # harry is not the author of `game`
    resp = await client.put(
        f"/games/my/{game.id}/scenario",
        json=SNAKE_SCENARIO,
        cookies=auth_cookies(auth, harry),
    )
    assert resp.status_code == 422, resp.text
    assert resp.json()["type"] == "GameHasAnotherAuthor"


@pytest.mark.asyncio
async def test_keys_to_print(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    game: dto.FullGame,
):
    resp = await client.get(
        f"/games/my/{game.id}/keys/print",
        cookies=auth_cookies(auth, author),
    )
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"] == "application/pdf"
    assert f'filename="keys_{game.id}.pdf"' in resp.headers["content-disposition"]
    assert resp.read().startswith(b"%PDF")


@pytest.mark.asyncio
async def test_keys_to_print_of_foreign_game_forbidden(
    client: AsyncClient,
    auth: AuthProperties,
    harry: dto.Player,
    game: dto.FullGame,
):
    resp = await client.get(
        f"/games/my/{game.id}/keys/print",
        cookies=auth_cookies(auth, harry),
    )
    assert resp.status_code == 403, resp.text


def _with_level_ids(scenario: dict, *ids: str) -> dict:
    renamed = deepcopy(scenario)
    for level, id_ in zip(renamed["levels"], ids, strict=True):
        level["id"] = id_
    return renamed


@pytest.mark.asyncio
async def test_rename_level_keeps_its_row(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    dao: HolderDao,
    check_dao: HolderDao,
    retort: Retort,
):
    game = await create_game(author=author, name="draft to rename level", dao=GameCreatorImpl(dao))
    await dao.commit()
    cookies = auth_cookies(auth, author)
    resp = await client.put(f"/games/my/{game.id}/scenario", json=SNAKE_SCENARIO, cookies=cookies)
    assert resp.status_code == 200, resp.text
    before = {
        lvl.name_id: lvl.db_id for lvl in retort.load(resp.json(), responses.FullGame).levels
    }

    scenario = _with_level_ids(SNAKE_SCENARIO, "first", "finale")
    scenario["__changes__"] = {"level_rename": [{"old": "second", "new": "finale"}]}
    resp = await client.put(f"/games/my/{game.id}/scenario", json=scenario, cookies=cookies)
    assert resp.status_code == 200, resp.text

    after = {lvl.name_id: lvl.db_id for lvl in retort.load(resp.json(), responses.FullGame).levels}
    assert after == {"first": before["first"], "finale": before["second"]}
    assert await check_dao.level.count() == 2


@pytest.mark.asyncio
async def test_swap_level_names(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    dao: HolderDao,
    check_dao: HolderDao,
    retort: Retort,
):
    game = await create_game(author=author, name="draft to swap levels", dao=GameCreatorImpl(dao))
    await dao.commit()
    cookies = auth_cookies(auth, author)
    resp = await client.put(f"/games/my/{game.id}/scenario", json=SNAKE_SCENARIO, cookies=cookies)
    assert resp.status_code == 200, resp.text
    before = {
        lvl.name_id: lvl.db_id for lvl in retort.load(resp.json(), responses.FullGame).levels
    }

    scenario = _with_level_ids(SNAKE_SCENARIO, "second", "first")
    scenario["__changes__"] = {
        "level_rename": [{"old": "first", "new": "second"}, {"old": "second", "new": "first"}]
    }
    resp = await client.put(f"/games/my/{game.id}/scenario", json=scenario, cookies=cookies)
    assert resp.status_code == 200, resp.text

    levels = retort.load(resp.json(), responses.FullGame).levels
    assert [(lvl.name_id, lvl.db_id) for lvl in levels] == [
        ("second", before["first"]),
        ("first", before["second"]),
    ]
    assert await check_dao.level.count() == 2


@pytest.mark.asyncio
async def test_rename_of_unknown_level_refused(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    dao: HolderDao,
    check_dao: HolderDao,
):
    game = await create_game(author=author, name="draft bad rename", dao=GameCreatorImpl(dao))
    await dao.commit()
    cookies = auth_cookies(auth, author)
    resp = await client.put(f"/games/my/{game.id}/scenario", json=SNAKE_SCENARIO, cookies=cookies)
    assert resp.status_code == 200, resp.text

    scenario = _with_level_ids(SNAKE_SCENARIO, "first", "finale")
    scenario["__changes__"] = {"level_rename": [{"old": "missing", "new": "finale"}]}
    resp = await client.put(f"/games/my/{game.id}/scenario", json=scenario, cookies=cookies)
    assert resp.status_code >= 400
    assert await check_dao.level.count() == 2
