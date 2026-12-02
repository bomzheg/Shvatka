"""Server-side drafts of the web constructor (SHEP-0016).

A draft is written however broken the scenario in it is; only «Сохранить»
(`ChangeGameScenarioInteractor`) turns it into levels.
"""

import logging
from dataclasses import dataclass
from typing import Any

from shvatka.core.games.adapters import GameDraftEditor
from shvatka.core.games.drafts import (
    GameDraft,
    GameDraftState,
    check_draft_payload,
    check_draft_version,
)
from shvatka.core.interfaces.identity import IdentityProvider
from shvatka.core.players.player import check_allow_be_author
from shvatka.core.rules.game import check_game_editable
from shvatka.core.utils.exceptions import GameDraftConflict

logger = logging.getLogger(__name__)


@dataclass(kw_only=True, slots=True, frozen=True)
class GetGameDraftInteractor:
    dao: GameDraftEditor

    async def __call__(self, game_id: int, identity: IdentityProvider) -> GameDraftState:
        author = await identity.get_required_player()
        check_allow_be_author(author)
        # get_by_id with the author refuses anyone else's game
        game = await self.dao.get_by_id(id_=game_id, author=author)
        return GameDraftState(
            scenario_version=await self.dao.get_scenario_version(game.id),
            draft=await self.dao.get_draft(game.id),
        )


@dataclass(kw_only=True, slots=True, frozen=True)
class SaveGameDraftInteractor:
    dao: GameDraftEditor

    async def __call__(
        self,
        *,
        game_id: int,
        payload: dict[str, Any],
        version: int,
        base_scenario_version: int,
        identity: IdentityProvider,
    ) -> GameDraft:
        """Write the draft over `version`, the one the caller has (0: none yet)."""
        author = await identity.get_required_player()
        check_allow_be_author(author)
        game = await self.dao.get_by_id(id_=game_id, author=author)
        check_game_editable(game)
        check_draft_version(version)
        check_draft_payload(payload)
        saved = await self.dao.save_draft(
            game_id=game.id,
            payload=payload,
            expected_version=version,
            base_scenario_version=base_scenario_version,
            author=author,
        )
        if saved is None:
            current = await self.dao.get_draft(game.id)
            raise GameDraftConflict(
                text=f"draft of game {game.id} is not at version {version}",
                game=game,
                player=author,
                draft_version=current.version if current else 0,
                draft_updated_at=current.updated_at if current else None,
            )
        await self.dao.commit()
        return saved


@dataclass(kw_only=True, slots=True, frozen=True)
class DiscardGameDraftInteractor:
    dao: GameDraftEditor

    async def __call__(self, game_id: int, identity: IdentityProvider) -> None:
        """Drop the draft — allowed in any status, there is nothing in it to protect."""
        author = await identity.get_required_player()
        check_allow_be_author(author)
        game = await self.dao.get_by_id(id_=game_id, author=author)
        await self.dao.delete_draft(game.id)
        await self.dao.commit()
