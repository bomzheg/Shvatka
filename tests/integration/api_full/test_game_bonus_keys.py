import copy
from io import BytesIO
from zipfile import ZipFile

import pytest
import yaml
from httpx import AsyncClient

from shvatka.api.app.dependencies.auth import AuthProperties
from shvatka.core.models import dto
from shvatka.core.models.dto import scn
from shvatka.core.services.game import create_game
from shvatka.infrastructure.db.dao.complex.game import GameCreatorImpl
from shvatka.infrastructure.db.dao.holder import HolderDao
from tests.integration.api_full.test_game_edit import SNAKE_SCENARIO, auth_cookies

GAME_CONDITIONS: list[dict] = [
    {
        "type": "EFFECTS_KEY",
        "keys": ["SHGAME"],
        "effects": {"id": "019d16d6-95f5-7c85-bae6-7a1a84932aee", "bonus_minutes": 2},
    },
]


def scenario_with_game_keys(conditions: list[dict] | None = None) -> dict:
    document = copy.deepcopy(SNAKE_SCENARIO)
    document[scn.GAME_WIDE_KEY] = {
        "conditions": GAME_CONDITIONS if conditions is None else conditions
    }
    return document


async def put_scenario(client: AsyncClient, cookies: dict[str, str], game_id: int, document: dict):
    return await client.put(f"/games/my/{game_id}/scenario", json=document, cookies=cookies)


async def new_game(author: dto.Player, dao: HolderDao) -> dto.Game:
    game = await create_game(author=author, name="game with game keys", dao=GameCreatorImpl(dao))
    await dao.commit()
    return game


@pytest.mark.asyncio
async def test_scenario_saves_game_keys(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    dao: HolderDao,
    check_dao: HolderDao,
):
    game = await new_game(author, dao)

    resp = await put_scenario(
        client, auth_cookies(auth, author), game.id, scenario_with_game_keys()
    )

    assert resp.status_code == 200, resp.text
    stored = await check_dao.game.get_game_wide(game.id)
    assert stored.conditions.get_keys() == {"SHGAME"}


@pytest.mark.asyncio
async def test_scenario_without_game_keys_keeps_them(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    dao: HolderDao,
    check_dao: HolderDao,
):
    game = await new_game(author, dao)
    cookies = auth_cookies(auth, author)
    resp = await put_scenario(client, cookies, game.id, scenario_with_game_keys())
    assert resp.status_code == 200, resp.text

    # a client that knows nothing about game keys must not wipe them
    resp = await put_scenario(client, cookies, game.id, SNAKE_SCENARIO)

    assert resp.status_code == 200, resp.text
    stored = await check_dao.game.get_game_wide(game.id)
    assert stored.conditions.get_keys() == {"SHGAME"}


@pytest.mark.asyncio
async def test_empty_game_keys_remove_them(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    dao: HolderDao,
    check_dao: HolderDao,
):
    game = await new_game(author, dao)
    cookies = auth_cookies(auth, author)
    resp = await put_scenario(client, cookies, game.id, scenario_with_game_keys())
    assert resp.status_code == 200, resp.text

    resp = await put_scenario(client, cookies, game.id, scenario_with_game_keys([]))

    assert resp.status_code == 200, resp.text
    assert (await check_dao.game.get_game_wide(game.id)).is_empty()


@pytest.mark.asyncio
async def test_game_key_with_level_up_is_refused(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    dao: HolderDao,
):
    game = await new_game(author, dao)
    conditions = copy.deepcopy(GAME_CONDITIONS)
    conditions[0]["effects"]["level_up"] = True

    resp = await put_scenario(
        client, auth_cookies(auth, author), game.id, scenario_with_game_keys(conditions)
    )

    assert resp.status_code == 422, resp.text
    body = resp.json()
    assert body["type"] == "ScenarioErrors"
    assert [e["type"] for e in body["properties"]["errors"]] == ["GameConditionsError"]


@pytest.mark.asyncio
async def test_level_key_repeating_a_kept_game_key_is_refused(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    dao: HolderDao,
):
    game = await new_game(author, dao)
    cookies = auth_cookies(auth, author)
    resp = await put_scenario(client, cookies, game.id, scenario_with_game_keys())
    assert resp.status_code == 200, resp.text
    document = copy.deepcopy(SNAKE_SCENARIO)
    document["levels"][1]["conditions"][0]["keys"] = ["SHGAME"]

    resp = await put_scenario(client, cookies, game.id, document)

    assert resp.status_code == 422, resp.text
    assert resp.json()["type"] == "GameConditionsError"


@pytest.mark.asyncio
async def test_zip_carries_game_keys(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    dao: HolderDao,
    check_dao: HolderDao,
):
    game = await new_game(author, dao)
    cookies = auth_cookies(auth, author)
    resp = await put_scenario(client, cookies, game.id, scenario_with_game_keys())
    assert resp.status_code == 200, resp.text

    exported = await client.get(f"/games/my/{game.id}/scenario/zip", cookies=cookies)

    assert exported.status_code == 200, exported.text
    document = yaml.safe_load(ZipFile(BytesIO(exported.content)).read("scn.yaml"))
    assert [c["keys"] for c in document[scn.GAME_WIDE_KEY]["conditions"]] == [["SHGAME"]]

    imported = await client.post(
        "/games/my/zip?overwrite=true",
        files={"file": ("scenario.zip", exported.content, "application/zip")},
        cookies=cookies,
    )

    assert imported.status_code == 200, imported.text
    stored = await check_dao.game.get_game_wide(game.id)
    assert stored.conditions.get_keys() == {"SHGAME"}


@pytest.mark.asyncio
async def test_author_reads_game_keys(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    dao: HolderDao,
):
    game = await new_game(author, dao)
    cookies = auth_cookies(auth, author)
    resp = await put_scenario(client, cookies, game.id, scenario_with_game_keys())
    assert resp.status_code == 200, resp.text

    resp = await client.get(f"/games/my/{game.id}/game_wide", cookies=cookies)

    assert resp.status_code == 200, resp.text
    (condition,) = resp.json()["conditions"]
    assert condition["type"] == "EFFECTS_KEY"
    assert condition["keys"] == ["SHGAME"]
    assert condition["effects"]["id"] == GAME_CONDITIONS[0]["effects"]["id"]
    assert condition["effects"]["bonus_minutes"] == 2


@pytest.mark.asyncio
async def test_game_without_game_keys_reads_empty(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    dao: HolderDao,
):
    game = await new_game(author, dao)

    resp = await client.get(f"/games/my/{game.id}/game_wide", cookies=auth_cookies(auth, author))

    assert resp.status_code == 200, resp.text
    assert resp.json()["conditions"] == []


@pytest.mark.asyncio
async def test_another_player_cant_read_game_keys(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    harry: dto.Player,
    dao: HolderDao,
):
    game = await new_game(author, dao)
    resp = await put_scenario(
        client, auth_cookies(auth, author), game.id, scenario_with_game_keys()
    )
    assert resp.status_code == 200, resp.text

    resp = await client.get(f"/games/my/{game.id}/game_wide", cookies=auth_cookies(auth, harry))

    assert resp.status_code != 200
    assert "SHGAME" not in resp.text
