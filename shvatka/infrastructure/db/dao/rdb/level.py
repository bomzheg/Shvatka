import typing
from datetime import datetime, tzinfo

from sqlalchemy import ScalarResult, Text, cast, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import contains_eager, joinedload

from shvatka.core.models import dto
from shvatka.core.models.dto.scn.level import LevelScenario
from shvatka.core.models.enums import GameStatus
from shvatka.core.search.dto import LevelWithGame
from shvatka.infrastructure.db import models

from .base import ILIKE_ESCAPE, BaseDAO, ilike_pattern


class LevelDao(BaseDAO[models.Level]):
    def __init__(
        self, session: AsyncSession, clock: typing.Callable[[tzinfo], datetime] = datetime.now
    ) -> None:
        super().__init__(models.Level, session, clock=clock)

    async def create(
        self,
        author: dto.Player,
        scn: LevelScenario,
        game: dto.Game | None = None,
        no_in_game: int | None = None,
    ) -> dto.Level:
        assert (game is None) == (no_in_game is None)
        level = models.Level(
            author_id=author.id,
            name_id=scn.id,
            scenario=scn,
            game_id=game.id if game is not None else None,
            number_in_game=no_in_game,
        )
        self._save(level)
        await self._flush(level)
        return level.to_dto(author)

    async def update_gamed(
        self,
        level: dto.Level,
        scn: LevelScenario,
        game: dto.Game,
        no_in_game: int,
    ) -> dto.GamedLevel:
        assert level.name_id == scn.id
        row = await self._get_by_id(level.db_id)
        row.scenario = scn
        row.game_id = game.id
        row.number_in_game = no_in_game
        await self._flush(row)
        return row.to_gamed_dto(level.author)

    async def update_scenario(self, level: dto.Level, scn: LevelScenario) -> dto.Level:
        assert level.name_id == scn.id
        row = await self._get_by_id(level.db_id)
        row.scenario = scn
        await self._flush(row)
        return row.to_dto(level.author)

    async def get_by_game_and_name_id(self, game: dto.Game, name_id: str) -> dto.Level | None:
        result: ScalarResult[models.Level] = await self.session.scalars(
            select(models.Level)
            .options(joinedload(models.Level.author).joinedload(models.Player.user))
            .where(
                models.Level.game_id == game.id,
                models.Level.name_id == name_id,
            )
        )
        level = result.one_or_none()
        if level is None:
            return None
        return level.to_dto(level.author.to_dto_user_prefetched())

    async def get_game_levels(self, game: dto.Game) -> list[dto.Level]:
        result: ScalarResult[models.Level] = await self.session.scalars(
            select(models.Level)
            .options(joinedload(models.Level.author).joinedload(models.Player.user))
            .where(models.Level.game_id == game.id)
            .order_by(models.Level.number_in_game)
        )
        return [level.to_dto(level.author.to_dto_user_prefetched()) for level in result.all()]

    async def is_free_name_id_exist(self, author: dto.Player, name_id: str) -> bool:
        result = await self.session.scalars(
            select(models.Level.id)
            .where(
                models.Level.name_id == name_id,
                models.Level.author_id == author.id,
                models.Level.game_id.is_(None),
            )
            .limit(1)
        )
        return result.one_or_none() is not None

    async def get_all_my(self, author: dto.Player) -> list[dto.Level]:
        result: ScalarResult[models.Level] = await self.session.scalars(
            select(models.Level).where(models.Level.author_id == author.id)
        )
        levels = result.all()
        return [level.to_dto(author) for level in levels]

    async def get_by_id(self, id_: int) -> dto.Level:
        level = await self._get_by_id(
            id_,
            (joinedload(models.Level.author).joinedload(models.Player.user),),
        )
        return level.to_dto(level.author.to_dto_user_prefetched())

    async def search_in_completed_games(self, text: str) -> list[LevelWithGame]:
        pattern = ilike_pattern(text)
        result: ScalarResult[models.Level] = await self.session.scalars(
            select(models.Level)
            .join(models.Level.game)
            .options(
                contains_eager(models.Level.game)
                .joinedload(models.Game.author)
                .options(
                    joinedload(models.Player.user),
                ),
                joinedload(models.Level.author).options(
                    joinedload(models.Player.user),
                ),
            )
            .where(
                models.Game.status == GameStatus.complete,
                or_(
                    models.Level.name_id.ilike(pattern, escape=ILIKE_ESCAPE),
                    cast(models.Level.scenario, Text).ilike(pattern, escape=ILIKE_ESCAPE),
                ),
            )
            .order_by(models.Game.number, models.Level.number_in_game)
        )
        found: list[LevelWithGame] = []
        for level in result.unique().all():
            game = level.game.to_dto(level.game.author.to_dto_user_prefetched())
            found.append(
                LevelWithGame(
                    level=level.to_dto(level.author.to_dto_user_prefetched()),
                    game=game,
                )
            )
        return found

    async def unlink(self, level: dto.Level):
        await self.session.execute(
            update(models.Level).where(models.Level.id == level.db_id).values(game_id=None)
        )

    async def unlink_all(self, game: dto.Game):
        await self.session.execute(
            update(models.Level)
            .where(models.Level.game_id == game.id)
            .values(
                game_id=None,
                number_in_game=None,
            )
        )

    async def transfer_game_levels(self, game: dto.Game, new_author: dto.Player) -> None:
        await self.session.execute(
            update(models.Level)
            .where(models.Level.game_id == game.id)
            .values(author_id=new_author.id)
        )

    async def link_to_game(self, level: dto.Level, game: dto.Game) -> dto.GamedLevel:
        max_level = await self.get_max_level_number(game)
        await self.session.execute(
            update(models.Level)
            .where(models.Level.id == level.db_id)
            .values(game_id=game.id, number_in_game=max_level + 1)
        )
        level.game_id = game.id
        level.number_in_game = max_level + 1
        return typing.cast(dto.GamedLevel, level)

    async def get_max_level_number(self, game: dto.Game) -> int:
        result = await self.session.execute(
            select(models.Level)
            .where(models.Level.game_id == game.id)
            .order_by(models.Level.number_in_game.desc())
            .limit(1)
        )
        max_level: models.Level | None = result.scalar_one_or_none()
        if max_level:
            return max_level.number_in_game
        return -1

    async def get_by_number(self, game: dto.Game, level_number: int) -> dto.GamedLevel:
        result = await self.session.execute(
            select(models.Level)
            .where(
                models.Level.game_id == game.id,
                models.Level.number_in_game == level_number,
            )
            .options(
                joinedload(models.Level.author).joinedload(models.Player.user),
            )
        )
        level: models.Level = result.scalar_one()
        return level.to_gamed_dto(level.author.to_dto_user_prefetched())

    async def update_number_in_game(self, game_id: int) -> None:
        lvls: ScalarResult[models.Level] = await self.session.scalars(
            select(models.Level)
            .where(models.Level.game_id == game_id)
            .order_by(models.Level.number_in_game)
        )
        for i, lvl in enumerate(lvls.all()):
            lvl.number_in_game = i

    async def delete(self, level_id: int) -> None:
        _level = await self._get_by_id(level_id)
        await self.session.delete(_level)

    async def transfer(self, level: dto.Level, new_author: dto.Player):
        await self.session.execute(
            update(models.Level)
            .where(models.Level.id == level.db_id)
            .values(author_id=new_author.id)
        )

    async def transfer_all(self, primary: dto.Player, secondary: dto.Player):
        await self.session.execute(
            update(models.Level)
            .where(models.Level.author_id == secondary.id)
            .values(author_id=primary.id)
        )
