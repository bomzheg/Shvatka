import logging
from abc import ABCMeta, abstractmethod
from dataclasses import dataclass
from typing import Protocol

from shvatka.core.games.release_interactors import (
    ClearReleasePostInteractor,
    SaveReleasePostInteractor,
)
from shvatka.core.interfaces.bus import (
    ActionRequestResolved,
    Bus,
    Event,
    NotificationsIssued,
    OneTimeTokenUsed,
    PushSubscriptionsExpired,
    ReleasePosted,
    ReleaseTakenDown,
)
from shvatka.core.notifications.interactors import (
    DisableExpiredPushSubscriptionsInteractor,
    IssueNotificationsInteractor,
)

logger = logging.getLogger(__name__)


class UsedOneTimeTokenInteractor(Protocol, metaclass=ABCMeta):
    @abstractmethod
    async def __call__(self, player_id: int) -> None:
        pass


class ActionResolvedInteractor(Protocol, metaclass=ABCMeta):
    @abstractmethod
    async def __call__(self, request_id: int) -> None:
        pass


@dataclass(kw_only=True)
class InMemoryBus(Bus):
    one_time_token: UsedOneTimeTokenInteractor
    action_resolved: ActionResolvedInteractor
    notifications_issued: IssueNotificationsInteractor
    release_posted: SaveReleasePostInteractor
    release_taken_down: ClearReleasePostInteractor
    push_expired: DisableExpiredPushSubscriptionsInteractor

    async def submit(self, event: Event) -> None:
        try:
            match event:
                case OneTimeTokenUsed(player_id=player_id):
                    await self.one_time_token(player_id=player_id)
                case ActionRequestResolved(request_id=request_id):
                    await self.action_resolved(request_id=request_id)
                case NotificationsIssued():
                    await self.notifications_issued(event)
                case ReleasePosted():
                    await self.release_posted(event)
                case ReleaseTakenDown():
                    await self.release_taken_down(event)
                case PushSubscriptionsExpired():
                    await self.push_expired(event)
                case _:
                    logger.warning("no handler for event %s", event)
        except Exception as e:
            logger.exception("error while processing event %s", event, exc_info=e)
