import typing
from collections.abc import Collection
from datetime import datetime, tzinfo
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from shvatka.core.games.drafts import GameDraft
from shvatka.core.models import dto
from shvatka.core.utils.datetime_utils import tz_utc
from shvatka.infrastructure.db import models

from .base import BaseDAO


class GameDraftDao(BaseDAO[models.GameDraft]):
    def __init__(
        self, session: AsyncSession, clock: typing.Callable[[tzinfo], datetime] = datetime.now
    ) -> None:
        super().__init__(models.GameDraft, session, clock=clock)

    async def get_draft(self, game_id: int) -> GameDraft | None:
        draft = await self.session.get(models.GameDraft, game_id, populate_existing=True)
        return to_dto(draft) if draft is not None else None

    async def save_draft(
        self,
        *,
        game_id: int,
        payload: dict[str, Any],
        expected_version: int,
        base_scenario_version: int,
        author: dto.Player,
    ) -> GameDraft | None:
        values = {
            "payload": payload,
            "version": expected_version + 1,
            "base_scenario_version": base_scenario_version,
            "updated_at": self.clock(tz_utc),
            "updated_by_id": author.id,
        }
        # the version check and the write are one statement, so two writers
        # can't both see the same version and both win
        if expected_version == 0:
            saved = await self.session.scalar(
                insert(models.GameDraft)
                .values(game_id=game_id, **values)
                .on_conflict_do_nothing(index_elements=[models.GameDraft.game_id])
                .returning(models.GameDraft),
                execution_options={"populate_existing": True},
            )
        else:
            saved = await self.session.scalar(
                update(models.GameDraft)
                .where(
                    models.GameDraft.game_id == game_id,
                    models.GameDraft.version == expected_version,
                )
                .values(**values)
                .returning(models.GameDraft),
                execution_options={"populate_existing": True},
            )
        return to_dto(saved) if saved is not None else None

    async def delete_draft(self, game_id: int) -> None:
        await self.session.execute(
            delete(models.GameDraft).where(models.GameDraft.game_id == game_id)
        )

    async def get_draft_timestamps(self, game_ids: Collection[int]) -> dict[int, datetime]:
        if not game_ids:
            return {}
        result = await self.session.execute(
            select(models.GameDraft.game_id, models.GameDraft.updated_at).where(
                models.GameDraft.game_id.in_(set(game_ids))
            )
        )
        return {row.game_id: row.updated_at for row in result}


def to_dto(draft: models.GameDraft) -> GameDraft:
    return GameDraft(
        game_id=draft.game_id,
        payload=draft.payload,
        version=draft.version,
        base_scenario_version=draft.base_scenario_version,
        updated_at=draft.updated_at,
        updated_by_id=draft.updated_by_id,
    )
