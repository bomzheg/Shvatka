from collections.abc import Iterable
from dataclasses import dataclass

from shvatka.core.interfaces.current_game import CurrentGameProvider
from shvatka.core.interfaces.dal.waiver import GameWaiversGetter, WaiverApprover
from shvatka.core.interfaces.identity import IdentityProvider
from shvatka.core.models import dto
from shvatka.core.models.enums import Played
from shvatka.core.services.organizers import check_can_check_waivers_draft, get_by_player
from shvatka.core.services.team import get_team_by_id
from shvatka.core.utils import exceptions
from shvatka.core.waiver.adapters import PollDraftsReader, WaiverVoteAdder, WaiverVoteGetter
from shvatka.core.waiver.services import (
    add_vote,
    get_all_played,
    get_vote_to_voted,
    replace_team_waivers,
)


class WaiverCompleteReaderInteractor:
    def __init__(self, dao: GameWaiversGetter) -> None:
        self.dao = dao

    async def __call__(self, game: dto.Game) -> dict[dto.Team, Iterable[dto.VotedPlayer]]:
        return await get_all_played(game, self.dao)


class TeamWaiversDraftReaderInteractor:
    def __init__(self, dao: WaiverVoteGetter) -> None:
        self.dao = dao

    async def __call__(
        self, game_id: int, identity: IdentityProvider
    ) -> dict[Played, list[dto.VotedPlayer]]:
        team_player = await identity.get_full_team_player()
        if team_player is None:
            raise exceptions.PlayerNotInTeam(
                player=await identity.get_player(), team=await identity.get_team()
            )
        return await get_vote_to_voted(team_player.team, self.dao)


@dataclass(kw_only=True, slots=True, frozen=True)
class ReplaceTeamWaiversInteractor:
    dao: WaiverApprover
    current_game: CurrentGameProvider

    async def __call__(
        self, identity: IdentityProvider, votes: dict[int, Played]
    ) -> list[dto.Waiver]:
        approver = await identity.get_required_player()
        team = await identity.get_required_team()
        game = await self.current_game.get_required_game()
        waivers = await replace_team_waivers(
            game=game,
            team=team,
            approver=approver,
            votes=votes,
            dao=self.dao,
        )
        await self.dao.commit()
        return waivers


class AddWaiverVoteInteractor:
    def __init__(self, dao: WaiverVoteAdder, current_game: CurrentGameProvider) -> None:
        self.dao = dao
        self.current_game = current_game

    async def __call__(self, identity: IdentityProvider, vote: Played) -> None:
        player = await identity.get_required_player()
        team = await identity.get_required_team()
        game = await self.current_game.get_required_game()
        await add_vote(
            game=game,
            team=team,
            player=player,
            vote=vote,
            dao=self.dao,
        )


class AllWaiversDraftReaderInteractor:
    def __init__(
        self,
        dao: PollDraftsReader,
        current_game: CurrentGameProvider,
    ) -> None:
        self.dao = dao
        self.current_game = current_game

    async def __call__(self, identity: IdentityProvider) -> dict[dto.Team, dict[Played, int]]:
        player = await identity.get_required_player()
        game = await self.current_game.get_required_game()
        org = await get_by_player(game=game, player=player, dao=self.dao)
        check_can_check_waivers_draft(org)
        team_ids = await self.dao.get_polled_teams()
        results: dict[dto.Team, dict[Played, int]] = {}
        for team_id in team_ids:
            team = await get_team_by_id(team_id, self.dao)
            results[team] = {
                played: len(players)
                for played, players in (await get_vote_to_voted(team, self.dao)).items()
            }
        return results
