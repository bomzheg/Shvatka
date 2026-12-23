import typing
import uuid
from collections.abc import Sequence
from datetime import datetime, tzinfo

from sqlalchemy import ScalarResult, delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from shvatka.core.models import dto, enums
from shvatka.core.models.dto import action
from shvatka.core.utils.datetime_utils import tz_utc
from shvatka.infrastructure.db import models

from .base import BaseDAO


class KeyTimeDao(BaseDAO[models.KeyTime]):
    def __init__(
        self, session: AsyncSession, clock: typing.Callable[[tzinfo], datetime] = datetime.now
    ) -> None:
        super().__init__(models.KeyTime, session, clock=clock)

    async def delete_by_game(self, game: dto.Game) -> None:
        await self.session.execute(delete(models.KeyTime).where(models.KeyTime.game_id == game.id))

    async def get_correct_typed_keys(
        self,
        level_time: dto.LevelTime,
        game: dto.Game,
        team: dto.Team,
    ) -> set[str]:
        result: ScalarResult[models.KeyTime] = await self.session.scalars(
            select(models.KeyTime).where(
                models.KeyTime.game_id == game.id,
                models.KeyTime.level_time_id == level_time.id,
                models.KeyTime.team_id == team.id,
                models.KeyTime.type_ != enums.KeyType.wrong,
            )
        )
        return {key.key_text for key in result.all()}

    async def get_typed_game_bonus_keys(self, game: dto.Game, team: dto.Team) -> set[str]:
        result: ScalarResult[str] = await self.session.scalars(
            select(models.KeyTime.key_text).where(
                models.KeyTime.game_id == game.id,
                models.KeyTime.team_id == team.id,
                models.KeyTime.type_ == enums.KeyType.game_bonus,
            )
        )
        return set(result.all())

    async def get_team_typed_keys(
        self,
        game: dto.Game,
        team: dto.Team,
        level_time: dto.LevelTime,
    ) -> list[dto.KeyTime]:
        result: ScalarResult[models.KeyTime] = await self.session.scalars(
            select(models.KeyTime)
            .options(
                joinedload(models.KeyTime.player).options(joinedload(models.Player.user)),
            )
            .where(
                models.KeyTime.game_id == game.id,
                models.KeyTime.level_time_id == level_time.id,
                models.KeyTime.team_id == team.id,
            )
        )
        return [
            key.to_dto(player=key.player.to_dto_user_prefetched(), team=team)
            for key in result.all()
        ]

    async def get_team_inserted_keys(
        self,
        game: dto.Game,
        team: dto.Team,
        level_times: Sequence[dto.LevelTime],
    ) -> list[dto.InsertedKey]:
        result: ScalarResult[models.KeyTime] = await self.session.scalars(
            select(models.KeyTime)
            .options(
                joinedload(models.KeyTime.player).options(joinedload(models.Player.user)),
                joinedload(models.KeyTime.event),
            )
            .where(
                models.KeyTime.game_id == game.id,
                models.KeyTime.level_time_id.in_([lt.id for lt in level_times]),
                models.KeyTime.team_id == team.id,
            )
            .order_by(models.KeyTime.enter_time.desc())
        )
        return [
            dto.InsertedKey.from_key_time(
                key_time=key.to_dto(player=key.player.to_dto_user_prefetched(), team=team),
                level_time_id=key.level_time_id,
                is_level_up=key.event.effects.level_up if key.event else False,
                parsed_key=dto.ParsedKey(
                    text=key.key_text,
                    type_=key.type_,
                    effect=key.event.effects if key.event else action.Effects(id=uuid.uuid4()),
                ),
            )
            for key in result.all()
        ]

    async def is_duplicate(self, level_time: dto.LevelTime, team: dto.Team, key: str) -> bool:
        result: ScalarResult[int] = await self.session.scalars(
            select(self.model.id)
            .where(
                models.KeyTime.game_id == level_time.game.id,
                models.KeyTime.level_time_id == level_time.id,
                models.KeyTime.team_id == team.id,
                models.KeyTime.key_text == key,
            )
            .limit(1)
        )
        return result.one_or_none() is not None

    async def save_key(
        self,
        key: str,
        team: dto.Team,
        level_time: dto.LevelTime,
        game: dto.Game,
        player: dto.Player,
        type_: enums.KeyType,
        is_duplicate: bool,
        event: dto.GameEvent | None = None,
        at: datetime | None = None,
    ) -> dto.KeyTime:
        if at is None:
            at = datetime.now(tz=tz_utc)
        key_time = models.KeyTime(
            key_text=key,
            team_id=team.id,
            level_number=level_time.level_number,
            level_time_id=level_time.id,
            game_id=game.id,
            player_id=player.id,
            type_=type_,
            is_duplicate=is_duplicate,
            event_id=event.id if event else None,
            enter_time=at,
        )
        self._save(key_time)
        return key_time.to_dto(player, team)

    async def get_typed_keys(self, game: dto.Game) -> list[dto.KeyTime]:
        result = await self.session.scalars(
            select(models.KeyTime)
            .where(models.KeyTime.game_id == game.id)
            .options(
                joinedload(models.KeyTime.team).options(
                    joinedload(models.Team.chat),
                    joinedload(models.Team.forum_team),
                    joinedload(models.Team.captain).options(joinedload(models.Player.user)),
                ),
                joinedload(models.KeyTime.player).options(joinedload(models.Player.user)),
            )
            .order_by(models.KeyTime.enter_time)
        )
        keys: Sequence[models.KeyTime] = result.all()
        return [
            key.to_dto(
                player=key.player.to_dto_user_prefetched(),
                team=key.team.to_dto_chat_prefetched(),
            )
            for key in keys
        ]

    async def get_typed_key_grouped(self, game: dto.Game) -> dict[dto.Team, list[dto.KeyTime]]:
        keys = await self.get_typed_keys(game)
        grouped: dict[dto.Team, list[dto.KeyTime]] = {}
        for key in keys:
            grouped.setdefault(key.team, []).append(key)
        return grouped

    async def replace_team_keys(self, primary: dto.Team, secondary: dto.Team):
        await self.session.execute(
            update(models.KeyTime)
            .where(models.KeyTime.team_id == secondary.id)
            .values(team_id=primary.id)
        )

    async def replace_player_keys(self, primary: dto.Player, secondary: dto.Player):
        await self.session.execute(
            update(models.KeyTime)
            .where(models.KeyTime.player_id == secondary.id)
            .values(player_id=primary.id)
        )
