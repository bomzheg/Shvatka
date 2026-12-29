from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Protocol

from shvatka.core.interfaces.dal.base import Committer
from shvatka.core.interfaces.dal.level_times import TeamPositionGetter
from shvatka.core.interfaces.dal.organizer import GameOrgsGetter
from shvatka.core.interfaces.dal.team import TeamByIdGetter
from shvatka.core.interfaces.dal.waiver import WaiverChecker
from shvatka.core.models import dto, enums
from shvatka.core.models.dto import action, scn


class GamePreparer(GameOrgsGetter, Protocol):
    async def delete_poll_data(self) -> None:
        raise NotImplementedError

    async def get_agree_teams(self, game: dto.Game) -> Iterable[dto.Team]:
        raise NotImplementedError

    async def get_poll_msg(self, team: dto.Team, game: dto.Game) -> int | None:
        raise NotImplementedError


class GamePlayerDao(
    Committer, WaiverChecker, GameOrgsGetter, TeamPositionGetter, TeamByIdGetter, Protocol
):
    async def lock_team_progress(self, team: dto.Team, game: dto.Game) -> None:
        """Wait until no other transaction is moving the team through the game.

        Held until this transaction ends: the commit (or rollback) releases it.
        """
        raise NotImplementedError

    async def lock_game_progress(self, game: dto.Game) -> None:
        """Wait until no other transaction is deciding whether the game is over.

        Taken only while already holding a team's lock, never the other way round.
        Held until this transaction ends.
        """
        raise NotImplementedError

    async def is_key_duplicate(self, level: dto.LevelTime, team: dto.Team, key: str) -> bool:
        raise NotImplementedError

    async def get_played_teams(self, game: dto.Game) -> Iterable[dto.Team]:
        raise NotImplementedError

    async def is_all_team_finished(self, game: dto.FullGame) -> bool:
        raise NotImplementedError

    async def get_correct_typed_keys(
        self,
        level_time: dto.LevelTime,
        game: dto.Game,
        team: dto.Team,
    ) -> set[str]:
        raise NotImplementedError

    async def get_game_wide(self, game: dto.Game) -> scn.GameWideScenario:
        raise NotImplementedError

    async def get_typed_game_bonus_keys(self, game: dto.Game, team: dto.Team) -> set[str]:
        raise NotImplementedError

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
        raise NotImplementedError

    async def get_team_typed_keys(
        self, game: dto.Game, team: dto.Team, level_time: dto.LevelTime
    ) -> list[dto.KeyTime]:
        raise NotImplementedError

    async def close_branch(self, level_time: dto.LevelTime, at: datetime) -> None:
        raise NotImplementedError

    async def open_branch(
        self, team: dto.Team, game: dto.Game, level_number: int, lane: int, at: datetime
    ) -> dto.LevelTime:
        raise NotImplementedError

    async def nominate(
        self, level_time: dto.LevelTime, targets: Sequence[int | None], at: datetime
    ) -> None:
        """Remember where the closed branch points at; None is the finish of the game."""
        raise NotImplementedError

    async def get_pending_nominations(
        self, team: dto.Team, game: dto.Game
    ) -> list[dto.Nomination]:
        """The oldest ones first."""
        raise NotImplementedError

    async def discharge(
        self, nominations: Sequence[dto.Nomination], opened: dto.LevelTime | None, at: datetime
    ) -> None:
        raise NotImplementedError

    async def finish(self, game: dto.Game) -> None:
        raise NotImplementedError

    async def get_next_level(self, level: dto.Level, game: dto.Game) -> dto.Level:
        raise NotImplementedError

    async def get_level_by_name(self, level_name: str, game: dto.Game) -> dto.Level | None:
        raise NotImplementedError

    async def get_level_time_by_id(
        self, id_: int, team: dto.Team, game: dto.Game
    ) -> dto.LevelTime:
        raise NotImplementedError

    async def save_event(
        self,
        team: dto.Team,
        game: dto.Game,
        level_time: dto.LevelTime,
        effects: action.Effects,
    ) -> dto.GameEvent:
        raise NotImplementedError

    async def save_timer(
        self,
        level_time: dto.LevelTime,
        event: dto.GameEvent,
    ) -> dto.Timer:
        raise NotImplementedError

    async def get_team_level_events(
        self, team: dto.Team, level_time: dto.LevelTime
    ) -> list[dto.GameEvent]:
        raise NotImplementedError
