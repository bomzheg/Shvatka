"""Server-side drafts of the web constructor (SHEP-0016)."""

import pytest
from httpx import AsyncClient

from shvatka.api.app.dependencies.auth import AuthProperties
from shvatka.core.games.drafts import DRAFT_MAX_BYTES
from shvatka.core.models import dto
from shvatka.infrastructure.db.dao.holder import HolderDao
from tests.integration.api_full.test_game_edit import SNAKE_SCENARIO, auth_cookies

# a draft is whatever the form holds: here a level with no keys at all, which
# no scenario save would take
BROKEN_DRAFT: dict = {
    "name": "half-written",
    "levels": [{"id": "first", "conditions": [], "time_hints": []}],
}


async def put_draft(
    client: AsyncClient,
    cookies: dict[str, str],
    game_id: int,
    *,
    version: int,
    base_scenario_version: int,
    payload: dict | None = None,
):
    return await client.put(
        f"/games/my/{game_id}/draft",
        json={
            "payload": BROKEN_DRAFT if payload is None else payload,
            "version": version,
            "base_scenario_version": base_scenario_version,
        },
        cookies=cookies,
    )


@pytest.mark.asyncio
async def test_no_draft_yet(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    game: dto.FullGame,
    check_dao: HolderDao,
):
    resp = await client.get(f"/games/my/{game.id}/draft", cookies=auth_cookies(auth, author))

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["draft"] is None
    assert body["is_stale"] is False
    assert body["scenario_version"] == await check_dao.game.get_scenario_version(game.id)


@pytest.mark.asyncio
async def test_save_and_read_draft(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    game: dto.FullGame,
    check_dao: HolderDao,
):
    cookies = auth_cookies(auth, author)
    base = await check_dao.game.get_scenario_version(game.id)

    first = await put_draft(client, cookies, game.id, version=0, base_scenario_version=base)
    assert first.status_code == 200, first.text
    assert first.json()["version"] == 1
    second = await put_draft(client, cookies, game.id, version=1, base_scenario_version=base)
    assert second.status_code == 200, second.text
    assert second.json()["version"] == 2

    stored = await check_dao.game_draft.get_draft(game.id)
    assert stored is not None
    assert stored.payload == BROKEN_DRAFT
    assert stored.version == 2
    assert stored.base_scenario_version == base
    assert stored.updated_by_id == author.id

    resp = await client.get(f"/games/my/{game.id}/draft", cookies=cookies)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["is_stale"] is False
    assert body["draft"]["payload"] == BROKEN_DRAFT
    assert body["draft"]["version"] == 2


@pytest.mark.asyncio
async def test_stale_version_is_a_conflict(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    game: dto.FullGame,
    check_dao: HolderDao,
):
    cookies = auth_cookies(auth, author)
    base = await check_dao.game.get_scenario_version(game.id)
    assert (
        await put_draft(client, cookies, game.id, version=0, base_scenario_version=base)
    ).is_success
    assert (
        await put_draft(client, cookies, game.id, version=1, base_scenario_version=base)
    ).is_success

    # a second tab still holding version 1
    stale = await put_draft(
        client, cookies, game.id, version=1, base_scenario_version=base, payload=SNAKE_SCENARIO
    )
    # and one that never saw the draft at all
    fresh = await put_draft(client, cookies, game.id, version=0, base_scenario_version=base)

    for resp in (stale, fresh):
        assert resp.status_code == 409, resp.text
        body = resp.json()
        assert body["type"] == "GameDraftConflict"
        assert body["properties"]["draft_version"] == 2
        assert body["properties"]["draft_updated_at"] is not None
    stored = await check_dao.game_draft.get_draft(game.id)
    assert stored is not None
    assert stored.payload == BROKEN_DRAFT


@pytest.mark.asyncio
async def test_draft_must_look_like_a_scenario(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    game: dto.FullGame,
    check_dao: HolderDao,
):
    cookies = auth_cookies(auth, author)
    resp = await put_draft(
        client, cookies, game.id, version=0, base_scenario_version=1, payload={"levels": {}}
    )

    assert resp.status_code == 422, resp.text
    assert resp.json()["type"] == "GameDraftNotCorrect"
    assert await check_dao.game_draft.get_draft(game.id) is None


@pytest.mark.asyncio
async def test_draft_over_the_cap_is_refused(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    game: dto.FullGame,
    check_dao: HolderDao,
):
    cookies = auth_cookies(auth, author)
    payload = {"name": "x" * DRAFT_MAX_BYTES, "levels": []}

    resp = await put_draft(
        client, cookies, game.id, version=0, base_scenario_version=1, payload=payload
    )

    assert resp.status_code == 413, resp.text
    assert resp.json()["type"] == "GameDraftTooLarge"
    assert await check_dao.game_draft.get_draft(game.id) is None


@pytest.mark.asyncio
async def test_only_the_author_has_a_draft(
    client: AsyncClient,
    auth: AuthProperties,
    harry: dto.Player,
    game: dto.FullGame,
    check_dao: HolderDao,
):
    cookies = auth_cookies(auth, harry)

    read = await client.get(f"/games/my/{game.id}/draft", cookies=cookies)
    write = await put_draft(client, cookies, game.id, version=0, base_scenario_version=1)

    assert not read.is_success
    assert not write.is_success
    assert await check_dao.game_draft.get_draft(game.id) is None


@pytest.mark.asyncio
async def test_no_draft_for_a_game_past_editing(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    game: dto.FullGame,
    dao: HolderDao,
    check_dao: HolderDao,
):
    # waivers still leave the game editable; a started one is not
    await dao.game.set_started(game)
    await dao.commit()

    resp = await put_draft(
        client, auth_cookies(auth, author), game.id, version=0, base_scenario_version=1
    )

    assert resp.status_code == 422, resp.text
    assert await check_dao.game_draft.get_draft(game.id) is None


@pytest.mark.asyncio
async def test_draft_goes_stale_when_the_scenario_is_written_elsewhere(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    game: dto.FullGame,
    dao: HolderDao,
    check_dao: HolderDao,
):
    cookies = auth_cookies(auth, author)
    base = await check_dao.game.get_scenario_version(game.id)
    assert (
        await put_draft(client, cookies, game.id, version=0, base_scenario_version=base)
    ).is_success
    # what the bot or a zip import does to the levels
    await dao.game.bump_scenario_version(game.id)
    await dao.commit()

    resp = await client.get(f"/games/my/{game.id}/draft", cookies=cookies)

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["is_stale"] is True
    assert body["scenario_version"] == base + 1
    assert body["draft"]["base_scenario_version"] == base


@pytest.mark.asyncio
async def test_saving_the_scenario_consumes_the_draft(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    game: dto.FullGame,
    check_dao: HolderDao,
):
    cookies = auth_cookies(auth, author)
    base = await check_dao.game.get_scenario_version(game.id)
    assert (
        await put_draft(client, cookies, game.id, version=0, base_scenario_version=base)
    ).is_success

    resp = await client.put(f"/games/my/{game.id}/scenario", json=SNAKE_SCENARIO, cookies=cookies)

    assert resp.status_code == 200, resp.text
    assert await check_dao.game_draft.get_draft(game.id) is None
    assert await check_dao.game.get_scenario_version(game.id) == base + 1


@pytest.mark.asyncio
async def test_discard_draft(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    game: dto.FullGame,
    check_dao: HolderDao,
):
    cookies = auth_cookies(auth, author)
    assert (
        await put_draft(client, cookies, game.id, version=0, base_scenario_version=1)
    ).is_success

    resp = await client.delete(f"/games/my/{game.id}/draft", cookies=cookies)

    assert resp.is_success, resp.text
    assert await check_dao.game_draft.get_draft(game.id) is None


@pytest.mark.asyncio
async def test_my_games_mark_drafts(
    client: AsyncClient,
    auth: AuthProperties,
    author: dto.Player,
    game: dto.FullGame,
):
    cookies = auth_cookies(auth, author)
    before = await client.get("/games/my", cookies=cookies)
    assert before.status_code == 200, before.text
    assert [g["draft_updated_at"] for g in before.json()["content"]] == [None]

    saved = await put_draft(client, cookies, game.id, version=0, base_scenario_version=1)
    assert saved.is_success, saved.text
    after = await client.get("/games/my", cookies=cookies)

    assert after.status_code == 200, after.text
    (listed,) = after.json()["content"]
    assert listed["id"] == game.id
    assert listed["draft_updated_at"] is not None
