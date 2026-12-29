from dataclasses import dataclass
from datetime import datetime

from shvatka.core.games.openings import Opening, OpeningPlanner, free_lane
from shvatka.core.games.routing import RoutingGraph, get_targets
from shvatka.core.interfaces.current_game import CurrentGameProvider
from shvatka.core.interfaces.dal.game_play import GamePlayerDao
from shvatka.core.models import dto
from shvatka.core.models.dto import action


@dataclass
class LevelRouter:
    """Moves a team from a level where its effects lead (SHEP-0004).

    Call it under the team's lock (SHEP-0021): two branches closing at once must see each other.
    """

    dao: GamePlayerDao
    current_game: CurrentGameProvider

    async def __call__(
        self, team: dto.Team, level_time: dto.LevelTime, effects: action.Effects, at: datetime
    ) -> None:
        game = await self.current_game.get_required_full_game()
        if effects.level_up:
            targets = get_targets(game, level_time.level_number, effects)
            await self.dao.close_branch(level_time, at=at)
            await self.dao.nominate(level_time, targets, at=at)
        else:
            await self._open_alongside(team, game, effects, at)
        await self._open_ready(team, game, at)

    async def _open_alongside(
        self, team: dto.Team, game: dto.FullGame, effects: action.Effects, at: datetime
    ) -> None:
        for number in game.get_level_numbers(effects.next_level or ()):
            position = await self.dao.get_position(team, game)
            if number in {branch.level_number for branch in position.branches}:
                continue
            lane = free_lane(0, {branch.lane for branch in position.branches})
            await self.dao.open_branch(team, game, number, lane=lane, at=at)

    async def _open_ready(self, team: dto.Team, game: dto.FullGame, at: datetime) -> None:
        planner = OpeningPlanner(
            graph=RoutingGraph.from_game(game),
            position=await self.dao.get_position(team, game),
            pending=await self.dao.get_pending_nominations(team, game),
        )
        for opening in planner.plan():
            await self._open(team, game, opening, at)

    async def _open(
        self, team: dto.Team, game: dto.FullGame, opening: Opening, at: datetime
    ) -> None:
        # a timer closes its branch at the planned moment, which may be earlier than
        # the moment another branch has already been closed at
        opened_at = max(at, *(n.nominated_at for n in opening.nominations))
        branch = opening.branch
        if branch is None and opening.level_number is not None:
            branch = await self.dao.open_branch(
                team, game, opening.level_number, lane=opening.lane, at=opened_at
            )
        await self.dao.discharge(opening.nominations, branch, at=opened_at)
