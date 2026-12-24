import typing
from collections.abc import Sequence
from datetime import datetime, tzinfo

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from shvatka.core.models import dto
from shvatka.infrastructure.db import models

from .base import BaseDAO


class NominationDao(BaseDAO[models.Nomination]):
    def __init__(
        self, session: AsyncSession, clock: typing.Callable[[tzinfo], datetime] = datetime.now
    ) -> None:
        super().__init__(models.Nomination, session, clock=clock)

    async def nominate(
        self, level_time: dto.LevelTime, targets: Sequence[int | None], at: datetime
    ) -> None:
        for level_number in targets:
            nomination = models.Nomination(
                game_id=level_time.game.id,
                team_id=level_time.team.id,
                level_number=level_number,
                level_time_id=level_time.id,
                nominated_at=at,
            )
            self._save(nomination)
            # one by one: a fork gives its first target the parent's lane, so ids keep the order
            await self._flush(nomination)

    async def get_pending(self, team: dto.Team, game: dto.Game) -> list[dto.Nomination]:
        result = await self.session.scalars(
            select(models.Nomination)
            .options(joinedload(models.Nomination.level_time))
            .where(
                models.Nomination.game_id == game.id,
                models.Nomination.team_id == team.id,
                models.Nomination.discharged_at.is_(None),
            )
            .order_by(models.Nomination.id)
        )
        return [nomination.to_dto() for nomination in result.all()]

    async def discharge(
        self, nominations: Sequence[dto.Nomination], opened: dto.LevelTime | None, at: datetime
    ) -> None:
        await self.session.execute(
            update(models.Nomination)
            .where(models.Nomination.id.in_([n.id for n in nominations]))
            .values(discharged_at=at, opened_level_time_id=opened.id if opened else None)
        )

    async def delete_by_game(self, game: dto.Game) -> None:
        await self.session.execute(
            delete(models.Nomination).where(models.Nomination.game_id == game.id)
        )

    async def replace_team_nominations(self, primary: dto.Team, secondary: dto.Team) -> None:
        await self.session.execute(
            update(models.Nomination)
            .where(models.Nomination.team_id == secondary.id)
            .values(team_id=primary.id)
        )
