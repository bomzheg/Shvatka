import typing
from datetime import datetime, tzinfo

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from shvatka.core.models import dto
from shvatka.core.utils import exceptions
from shvatka.core.utils.datetime_utils import tz_utc
from shvatka.infrastructure.db import models

from .base import BaseDAO


class LevelTimeDao(BaseDAO[models.LevelTime]):
    def __init__(
        self, session: AsyncSession, clock: typing.Callable[[tzinfo], datetime] = datetime.now
    ) -> None:
        super().__init__(models.LevelTime, session, clock=clock)

    async def get_by_id(self, id_: int, team: dto.Team, game: dto.Game) -> dto.LevelTime:
        model = await self._get_by_id(id_)
        return model.to_dto(game=game, team=team)

    async def get_ids_by_game(self, game: dto.Game) -> list[int]:
        result = await self.session.scalars(
            select(models.LevelTime.id).where(models.LevelTime.game_id == game.id)
        )
        return list(result.all())

    async def delete_by_game(self, game: dto.Game) -> None:
        await self.session.execute(
            delete(models.LevelTime).where(models.LevelTime.game_id == game.id)
        )

    async def set_to_level(
        self,
        team: dto.Team,
        game: dto.Game,
        level_number: int,
        at: datetime | None = None,
    ) -> dto.LevelTime:
        if at is None:
            at = self.clock(tz_utc)
        level_time = models.LevelTime(
            game_id=game.id,
            team_id=team.id,
            level_number=level_number,
            start_at=at,
        )
        self._save(level_time)
        await self._flush(level_time)
        return level_time.to_dto(team=team, game=game)

    async def set_finished(self, level_time: dto.LevelTime, at: datetime) -> None:
        await self.session.execute(
            update(models.LevelTime)
            .where(models.LevelTime.id == level_time.id)
            .values(finished_at=at)
        )

    async def lock_team_progress(self, team: dto.Team, game: dto.Game) -> None:
        # the two-int key form; lock_game_progress uses the one-bigint form, and
        # postgres keeps those two key spaces apart
        await self.session.execute(select(func.pg_advisory_xact_lock(game.id, team.id)))

    async def lock_game_progress(self, game: dto.Game) -> None:
        await self.session.execute(select(func.pg_advisory_xact_lock(game.id)))

    async def get_position(self, team: dto.Team, game: dto.Game) -> list[dto.LevelTime]:
        level_times = await self.get_team_level_times(team, game)
        if not level_times:
            # not to be mistaken for a finished team, whose position is empty too
            raise exceptions.TeamCurrentLevelNotFound(team=team, game=game)
        return [lt for lt in level_times if lt.finished_at is None]

    async def get_current_level_time(self, team: dto.Team, game: dto.Game) -> dto.LevelTime:
        """The latest level of the team; a finished team has already left it.

        Only for the web API, which still shows one level (SHEP-0004, phase 2).
        Everything that moves a team asks for its position.
        """
        db = await self._get_current(team.id, game.id)
        if db is None:
            raise exceptions.TeamCurrentLevelNotFound(team=team, game=game)
        return db.to_dto(team=team, game=game)

    async def _get_current(self, team_id: int, game_id: int) -> models.LevelTime | None:
        result = await self.session.execute(
            select(models.LevelTime)
            .where(
                models.LevelTime.team_id == team_id,
                models.LevelTime.game_id == game_id,
            )
            .order_by(models.LevelTime.start_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def get_team_level_times(self, team: dto.Team, game: dto.Game) -> list[dto.LevelTime]:
        result = await self.session.scalars(
            select(models.LevelTime)
            .where(
                models.LevelTime.game_id == game.id,
                models.LevelTime.team_id == team.id,
            )
            .order_by(models.LevelTime.start_at, models.LevelTime.id)
        )
        return [lt.to_dto(game=game, team=team) for lt in result.all()]

    async def get_game_level_times(self, game: dto.Game) -> list[dto.LevelTime]:
        result = await self.session.scalars(
            select(models.LevelTime)
            .where(models.LevelTime.game_id == game.id)
            .options(
                joinedload(models.LevelTime.team)
                .joinedload(models.Team.captain)
                .joinedload(models.Player.user),
                joinedload(models.LevelTime.team).joinedload(models.Team.chat),
                joinedload(models.LevelTime.team).joinedload(models.Team.forum_team),
            )
            .order_by(
                models.LevelTime.team_id,
                models.LevelTime.start_at,
            )
        )
        return [
            lt.to_dto(
                game=game,
                team=lt.team.to_dto_chat_prefetched(),
            )
            for lt in result.all()
        ]

    async def get_game_level_times_by_teams(
        self, game: dto.Game
    ) -> dict[dto.Team, list[dto.LevelTime]]:
        level_times = await self.get_game_level_times(game)
        result: dict[dto.Team, list[dto.LevelTime]] = {}
        for lt in level_times:
            result.setdefault(lt.team, []).append(lt)
        return result

    async def get_game_level_times_with_hints(
        self, game: dto.FullGame
    ) -> dict[dto.Team, list[dto.LevelTimeOnGame]]:
        level_times = await self.get_game_level_times(game)
        result: dict[dto.Team, list[dto.LevelTimeOnGame]] = {}
        for lt in level_times:
            # an author may drop levels of a finished game
            if lt.level_number < len(game.levels):
                hint = self._get_hint(game, lt)
                name_id = game.levels[lt.level_number].name_id
            else:
                hint = None
                name_id = None
            result.setdefault(lt.team, []).append(lt.to_on_game(hint=hint, name_id=name_id))
        return result

    def _get_hint(self, game: dto.FullGame, level_times: dto.LevelTime) -> dto.SpyHintInfo:
        hint = game.levels[level_times.level_number].get_hint_by_time(
            self.clock(tz_utc) - level_times.start_at
        )
        return dto.SpyHintInfo(time=hint.time, number=hint.number)

    async def replace_team_levels(self, primary: dto.Team, secondary: dto.Team):
        await self.session.execute(
            update(models.LevelTime)
            .where(models.LevelTime.team_id == secondary.id)
            .values(team_id=primary.id)
        )
