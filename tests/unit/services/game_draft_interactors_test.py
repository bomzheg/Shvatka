from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any

import pytest

from shvatka.core.games.draft_interactors import (
    DiscardGameDraftInteractor,
    GetGameDraftInteractor,
    SaveGameDraftInteractor,
)
from shvatka.core.games.drafts import GameDraft
from shvatka.core.games.editor_interactors import MyGamesInteractor
from shvatka.core.models import dto
from shvatka.core.models.enums import GameStatus
from shvatka.core.utils import exceptions
from tests.fixtures.identity import MockIdentityProvider
from tests.unit.services.game_edit_interactors_test import make_game, make_player

NOW = datetime(2026, 12, 2, 12, tzinfo=UTC)
PAYLOAD = {"name": "my game", "levels": [{"id": "half"}]}


@dataclass
class FakeDraftDao:
    game: dto.Game
    scenario_version: int = 3
    draft: GameDraft | None = None
    committed: int = 0
    games: list[dto.Game] = field(default_factory=list)

    async def get_by_id(self, id_: int, author: dto.Player | None = None) -> dto.Game:
        if author is not None and author.id != self.game.author.id:
            raise exceptions.GameHasAnotherAuthor(game_id=id_, player=author)
        return self.game

    async def get_scenario_version(self, game_id: int) -> int:
        return self.scenario_version

    async def get_draft(self, game_id: int) -> GameDraft | None:
        return self.draft

    async def save_draft(
        self,
        *,
        game_id: int,
        payload: dict[str, Any],
        expected_version: int,
        base_scenario_version: int,
        author: dto.Player,
    ) -> GameDraft | None:
        current = self.draft.version if self.draft else 0
        if current != expected_version:
            return None
        self.draft = GameDraft(
            game_id=game_id,
            payload=payload,
            version=expected_version + 1,
            base_scenario_version=base_scenario_version,
            updated_at=NOW,
            updated_by_id=author.id,
        )
        return self.draft

    async def delete_draft(self, game_id: int) -> None:
        self.draft = None

    async def get_all_by_author(self, author: dto.Player) -> list[dto.Game]:
        return self.games

    async def get_draft_timestamps(self, game_ids: Any) -> dict[int, datetime]:
        if self.draft is None or self.draft.game_id not in game_ids:
            return {}
        return {self.draft.game_id: self.draft.updated_at}

    async def commit(self) -> None:
        self.committed += 1


def make_dao(status: GameStatus = GameStatus.underconstruction) -> FakeDraftDao:
    return FakeDraftDao(game=make_game(make_player(1), status))


@pytest.mark.asyncio
async def test_save_then_save_over_it():
    dao = make_dao()
    save = SaveGameDraftInteractor(dao=dao)
    identity = MockIdentityProvider(player=dao.game.author)

    first = await save(
        game_id=10, payload=PAYLOAD, version=0, base_scenario_version=3, identity=identity
    )
    second = await save(
        game_id=10, payload=PAYLOAD, version=1, base_scenario_version=3, identity=identity
    )

    assert (first.version, second.version) == (1, 2)
    assert dao.committed == 2


@pytest.mark.asyncio
async def test_save_over_a_moved_draft_names_the_current_one():
    dao = make_dao()
    save = SaveGameDraftInteractor(dao=dao)
    identity = MockIdentityProvider(player=dao.game.author)
    await save(game_id=10, payload=PAYLOAD, version=0, base_scenario_version=3, identity=identity)

    with pytest.raises(exceptions.GameDraftConflict) as e:
        await save(
            game_id=10, payload=PAYLOAD, version=0, base_scenario_version=3, identity=identity
        )

    assert e.value.draft_version == 1
    assert e.value.draft_updated_at == NOW
    assert e.value.get_properties()["draft_updated_at"] == NOW.isoformat()
    assert dao.committed == 1


@pytest.mark.asyncio
async def test_save_refused_once_the_game_is_not_editable():
    dao = make_dao(GameStatus.started)
    save = SaveGameDraftInteractor(dao=dao)

    with pytest.raises(exceptions.CantEditGame):
        await save(
            game_id=10,
            payload=PAYLOAD,
            version=0,
            base_scenario_version=3,
            identity=MockIdentityProvider(player=dao.game.author),
        )
    assert dao.draft is None


@pytest.mark.asyncio
async def test_save_refused_for_another_player():
    dao = make_dao()

    with pytest.raises(exceptions.GameHasAnotherAuthor):
        await SaveGameDraftInteractor(dao=dao)(
            game_id=10,
            payload=PAYLOAD,
            version=0,
            base_scenario_version=3,
            identity=MockIdentityProvider(player=make_player(2)),
        )
    assert dao.draft is None


@pytest.mark.asyncio
async def test_get_reports_staleness():
    dao = make_dao()
    identity = MockIdentityProvider(player=dao.game.author)
    await SaveGameDraftInteractor(dao=dao)(
        game_id=10, payload=PAYLOAD, version=0, base_scenario_version=3, identity=identity
    )
    dao.scenario_version = 4

    state = await GetGameDraftInteractor(dao=dao)(game_id=10, identity=identity)

    assert state.scenario_version == 4
    assert state.draft is not None
    assert state.is_stale


@pytest.mark.asyncio
async def test_discard_works_in_any_status():
    dao = make_dao(GameStatus.started)
    dao.draft = GameDraft(
        game_id=10,
        payload=PAYLOAD,
        version=5,
        base_scenario_version=3,
        updated_at=NOW,
        updated_by_id=1,
    )

    await DiscardGameDraftInteractor(dao=dao)(
        game_id=10, identity=MockIdentityProvider(player=dao.game.author)
    )

    assert dao.draft is None
    assert dao.committed == 1


@pytest.mark.asyncio
async def test_my_games_carry_draft_timestamps():
    dao = make_dao()
    other = replace(make_game(dao.game.author, GameStatus.ready), id=11)
    dao.games = [dao.game, other]
    identity = MockIdentityProvider(player=dao.game.author)
    await SaveGameDraftInteractor(dao=dao)(
        game_id=10, payload=PAYLOAD, version=0, base_scenario_version=3, identity=identity
    )

    games = await MyGamesInteractor(dao=dao)(identity=identity)

    assert [(g.game.id, g.draft_updated_at) for g in games] == [(10, NOW), (11, None)]
