import typing
from collections.abc import Collection, Sequence
from dataclasses import asdict
from datetime import datetime, tzinfo

from sqlalchemy import ScalarResult, func, or_, select, update
from sqlalchemy.exc import NoResultFound
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from shvatka.core.models import dto
from shvatka.core.models.dto import hints, scn
from shvatka.core.models.dto.scn.game import GameScenario
from shvatka.core.models.enums import GameStatus
from shvatka.core.models.enums.game_status import ACTIVE_STATUSES
from shvatka.core.utils.datetime_utils import tz_utc
from shvatka.core.utils.exceptions import GameHasAnotherAuthor, GameNotFound
from shvatka.infrastructure.db import models

from .base import ILIKE_ESCAPE, BaseDAO, ilike_pattern


class GameDao(BaseDAO[models.Game]):
    def __init__(
        self, session: AsyncSession, clock: typing.Callable[[tzinfo], datetime] = datetime.now
    ) -> None:
        super().__init__(models.Game, session, clock=clock)

    async def upsert_game(
        self,
        author: dto.Player,
        scn: GameScenario,
    ) -> dto.Game:
        try:
            game = await self._get_by_author_and_scn(author, scn)
        except NoResultFound:
            game = models.Game(
                author_id=author.id,
                name=scn.name,
                status=GameStatus.underconstruction,
            )
            self._save(game)
        await self._flush(game)
        return game.to_dto(author)

    async def _get_by_author_and_scn(self, author: dto.Player, scn: GameScenario) -> models.Game:
        result: ScalarResult[models.Game] = await self.session.scalars(
            select(models.Game).where(
                models.Game.name == scn.name,
                models.Game.author_id == author.id,
            )
        )
        return result.one()

    async def get_full(self, id_: int) -> dto.FullGame:
        game_db = await self._get_by_id(
            id_,
            (
                joinedload(models.Game.levels),
                joinedload(models.Game.author).options(
                    joinedload(models.Player.user),
                ),
            ),
        )
        author = game_db.author.to_dto_user_prefetched()
        return game_db.to_full_dto(
            author=author,
            levels=[level.to_gamed_dto(author) for level in game_db.levels],
        )

    async def add_levels(self, game: dto.Game) -> dto.FullGame:
        levels_db: ScalarResult[models.Level] = await self.session.scalars(
            select(models.Level)
            .where(models.Level.game_id == game.id)
            .order_by(models.Level.number_in_game)
        )
        levels = [lvl.to_gamed_dto(game.author) for lvl in levels_db]
        return game.to_full_game(levels=levels)

    async def get_by_id(self, id_: int, author: dto.Player | None = None) -> dto.Game:
        try:
            if not author:
                options = (
                    joinedload(models.Game.author).options(
                        joinedload(models.Player.user),
                    ),
                )
                game = await self._get_by_id(id_, options)
                author = game.author.to_dto_user_prefetched()
            else:
                game = await self._get_by_id(id_)
        except NoResultFound as e:
            raise GameNotFound(game_id=id_) from e
        if author and game.author_id != author.id:
            raise GameHasAnotherAuthor(game_id=game.id, player=author)
        return game.to_dto(author)

    async def get_preview(self, id_: int, author: dto.Player | None = None) -> dto.PreviewGame:
        game = await self.get_by_id(id_, author)
        levels: ScalarResult[int] = await self.session.scalars(
            select(models.Level.id).where(models.Level.game_id == id_)
        )
        return dto.PreviewGame.from_game(game, levels_count=len(levels.all()))

    async def get_all_by_author(self, author: dto.Player) -> list[dto.Game]:
        result: ScalarResult[models.Game] = await self.session.scalars(
            select(models.Game).where(
                models.Game.author_id == author.id,
                models.Game.status != GameStatus.complete,
            )
        )
        games = result.all()
        return [game.to_dto(author) for game in games]

    async def get_completed_games(self) -> list[dto.Game]:
        result = await self.session.scalars(
            select(models.Game)
            .options(
                joinedload(models.Game.author).options(
                    joinedload(models.Player.user),
                )
            )
            .where(
                models.Game.status == GameStatus.complete,
                models.Game.number.is_not(None),
            )
            .order_by(models.Game.number.desc(), models.Game.start_at.desc())
        )
        games: Sequence[models.Game] = result.all()
        return [game.to_dto(game.author.to_dto_user_prefetched()) for game in games]

    async def get_by_statuses(self, statuses: Collection[GameStatus]) -> list[dto.Game]:
        result = await self.session.scalars(
            select(models.Game)
            .options(
                joinedload(models.Game.author).options(
                    joinedload(models.Player.user),
                )
            )
            .where(models.Game.status.in_(statuses))
            .order_by(models.Game.id.desc())
        )
        games: Sequence[models.Game] = result.all()
        return [game.to_dto(game.author.to_dto_user_prefetched()) for game in games]

    async def search_completed(self, text: str) -> list[dto.Game]:
        result = await self.session.scalars(
            select(models.Game)
            .options(
                joinedload(models.Game.author).options(
                    joinedload(models.Player.user),
                )
            )
            .where(
                models.Game.status == GameStatus.complete,
                models.Game.number.is_not(None),
                models.Game.name.ilike(ilike_pattern(text), escape=ILIKE_ESCAPE),
            )
            .order_by(models.Game.number.desc())
        )
        games: Sequence[models.Game] = result.all()
        return [game.to_dto(game.author.to_dto_user_prefetched()) for game in games]

    async def start_waivers(self, game: dto.Game):
        await self.set_status(game, GameStatus.getting_waivers)

    async def start(self, game: dto.Game):
        await self.set_status(game, GameStatus.started)

    async def set_status(self, game: dto.Game, status: GameStatus):
        await self.session.execute(
            update(models.Game).where(models.Game.id == game.id).values(status=status)
        )
        game.status = status

    async def get_active_game(self) -> dto.Game | None:
        result = await self.session.scalars(
            select(models.Game)
            .where(models.Game.status.in_(ACTIVE_STATUSES))
            .options(
                joinedload(models.Game.author).options(
                    joinedload(models.Player.user),
                )
            )
        )
        try:
            game: models.Game = result.one()
        except NoResultFound:
            return None
        return game.to_dto(game.author.to_dto_user_prefetched())

    async def create_game(self, author: dto.Player, name: str) -> dto.Game:
        game_db = models.Game(
            author_id=author.id,
            name=name,
            status=GameStatus.underconstruction,
        )
        self._save(game_db)
        await self._flush(game_db)
        return game_db.to_dto(author)

    async def set_start_at(self, game: dto.Game, start_at: datetime):
        await self.session.execute(
            update(models.Game)
            .where(models.Game.id == game.id)
            .values(start_at=start_at.astimezone(tz_utc))
        )
        game.start_at = start_at

    async def cancel_start(self, game: dto.Game):
        await self.session.execute(
            update(models.Game).where(models.Game.id == game.id).values(start_at=None)
        )

    async def bump_scenario_version(self, game_id: int) -> None:
        await self.session.execute(
            update(models.Game)
            .where(models.Game.id == game_id)
            .values(scenario_version=models.Game.scenario_version + 1)
        )

    async def get_scenario_version(self, game_id: int) -> int:
        result = await self.session.scalar(
            select(models.Game.scenario_version).where(models.Game.id == game_id)
        )
        if result is None:
            raise GameNotFound(game_id=game_id)
        return result

    async def rename_game(self, game: dto.Game, new_name: str):
        await self.session.execute(
            update(models.Game).where(models.Game.id == game.id).values(name=new_name)
        )

    async def set_started(self, game: dto.Game):
        await self.set_status(game, GameStatus.started)

    async def set_finished(self, game: dto.Game):
        await self.set_status(game, GameStatus.finished)

    async def set_completed(self, game: dto.Game) -> None:
        await self.set_status(game, GameStatus.complete)

    async def set_published_channel_id(self, game: dto.Game, channel_id: int):
        await self.session.execute(
            update(models.Game)
            .where(models.Game.id == game.id)
            .values(published_channel_id=channel_id)
        )

    async def get_game_by_name(self, name: str, author: dto.Player) -> dto.Game:
        game = await self._get_game_by_name(name)
        if game is None:
            raise NoResultFound
        return game.to_dto(author)

    async def transfer(self, game: dto.Game, new_author: dto.Player):
        await self.session.execute(
            update(models.Game).where(models.Game.id == game.id).values(author_id=new_author.id)
        )

    async def get_game_by_number(self, number: int) -> dto.Game:
        result: ScalarResult[models.Game] = await self.session.scalars(
            select(models.Game)
            .where(models.Game.number == number)
            .options(
                joinedload(models.Game.author).options(
                    joinedload(models.Player.user),
                )
            )
        )
        game_db = result.one()
        return game_db.to_dto(game_db.author.to_dto_user_prefetched())

    async def transfer_all(self, primary: dto.Player, secondary: dto.Player):
        await self.session.execute(
            update(models.Game)
            .where(models.Game.author_id == secondary.id)
            .values(author_id=primary.id)
        )

    async def is_name_available(self, name: str) -> bool:
        return not bool(await self._get_game_by_name(name))

    async def set_number(self, game: dto.Game, number: int) -> None:
        await self.session.execute(
            update(models.Game).where(models.Game.id == game.id).values(number=number)
        )
        game.number = number

    async def get_max_number(self) -> int:
        result = await self.session.scalar(select(func.max(models.Game.number)))
        return result or 0

    async def set_results_photo(self, game: dto.Game, results_picture_file_id: str):
        await self.session.execute(
            update(models.Game)
            .where(models.Game.id == game.id)
            .values(results_picture_file_id=results_picture_file_id)
        )

    async def set_keys_url(self, game: dto.Game, url: str):
        await self.session.execute(
            update(models.Game).where(models.Game.id == game.id).values(keys_url=url)
        )

    async def get_release(self, game_id: int) -> dto.GameRelease | None:
        # only the release columns: loading the whole Game here would put it in
        # the identity map without its author, and a later get_by_id (which
        # relies on joinedload-ing the author) would get that stripped instance
        result = await self.session.execute(
            select(models.Game.release, models.Game.release_banner).where(
                models.Game.id == game_id
            )
        )
        row = result.one_or_none()
        if row is None or (row.release is None and row.release_banner is None):
            return None
        return dto.GameRelease(
            game_id=game_id,
            banner=row.release_banner,
            hints=row.release or [],
        )

    async def get_release_guids(self) -> dict[int, set[str]]:
        result = await self.session.execute(
            select(models.Game.id, models.Game.release, models.Game.release_banner).where(
                or_(models.Game.release.isnot(None), models.Game.release_banner.isnot(None))
            )
        )
        guids = {}
        for row in result:
            release = dto.GameRelease(
                game_id=row.id, banner=row.release_banner, hints=row.release or []
            )
            if release_guids := set(release.get_guids()):
                guids[row.id] = release_guids
        return guids

    async def get_game_conditions(self, game_id: int) -> scn.GameConditions:
        # only the column, for the same reason as in `get_release`
        result = await self.session.execute(
            select(models.Game.game_conditions).where(models.Game.id == game_id)
        )
        return result.scalar_one()

    async def set_game_conditions(self, game_id: int, conditions: scn.GameConditions) -> None:
        await self.session.execute(
            update(models.Game)
            .where(models.Game.id == game_id)
            .values(game_conditions=conditions or None)
        )

    async def get_game_conditions_guids(self) -> dict[int, set[str]]:
        result = await self.session.execute(
            select(models.Game.id, models.Game.game_conditions).where(
                models.Game.game_conditions.isnot(None)
            )
        )
        guids = {}
        for row in result:
            if conditions_guids := set(row.game_conditions.get_guids()):
                guids[row.id] = conditions_guids
        return guids

    async def save_release(
        self, game: dto.Game, banner: hints.PhotoHint | None, hints_: list[hints.AnyHint]
    ) -> None:
        await self.session.execute(
            update(models.Game)
            .where(models.Game.id == game.id)
            .values(release=hints_, release_banner=banner)
        )

    async def delete_release(self, game: dto.Game) -> None:
        # release_post is not cleared here: it is the view's, and the view still
        # needs it to take the messages down after this commit
        await self.session.execute(
            update(models.Game)
            .where(models.Game.id == game.id)
            .values(release=None, release_banner=None)
        )

    async def get_release_post(self, game_id: int) -> list[dto.BotMessage]:
        result = await self.session.scalars(
            select(models.Game.release_post).where(models.Game.id == game_id)
        )
        stored = result.one_or_none()
        if not stored:
            return []
        return [dto.BotMessage(**message) for message in stored]

    async def save_release_post(self, game_id: int, messages: list[dto.BotMessage]) -> None:
        await self.session.execute(
            update(models.Game)
            .where(models.Game.id == game_id)
            .values(release_post=[asdict(message) for message in messages])
        )

    async def clear_release_post(self, game_id: int) -> None:
        await self.session.execute(
            update(models.Game).where(models.Game.id == game_id).values(release_post=None)
        )

    async def is_author_game_by_name(self, name: str, author: dto.Player) -> bool:
        result = await self._get_game_by_name(name)
        if result is None:
            raise NoResultFound
        if result.author_id != author.id:
            return False
        return True

    async def _get_game_by_name(self, name: str) -> models.Game | None:
        result: ScalarResult[models.Game] = await self.session.scalars(
            select(models.Game).where(models.Game.name == name)
        )
        return result.one_or_none()
