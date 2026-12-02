from collections.abc import Collection
from datetime import datetime
from typing import Any, Protocol

from shvatka.core.games.drafts import GameDraft
from shvatka.core.models import dto


class ScenarioVersionBumper(Protocol):
    async def bump_scenario_version(self, game_id: int) -> None:
        raise NotImplementedError


class ScenarioVersionGetter(Protocol):
    async def get_scenario_version(self, game_id: int) -> int:
        raise NotImplementedError


class GameDraftGetter(Protocol):
    async def get_draft(self, game_id: int) -> GameDraft | None:
        raise NotImplementedError


class GameDraftSaver(Protocol):
    async def save_draft(
        self,
        *,
        game_id: int,
        payload: dict[str, Any],
        expected_version: int,
        base_scenario_version: int,
        author: dto.Player,
    ) -> GameDraft | None:
        """Returns None when the draft is no longer at `expected_version`."""
        raise NotImplementedError


class GameDraftDeleter(Protocol):
    async def delete_draft(self, game_id: int) -> None:
        raise NotImplementedError


class GameDraftTimestampsGetter(Protocol):
    async def get_draft_timestamps(self, game_ids: Collection[int]) -> dict[int, datetime]:
        raise NotImplementedError
