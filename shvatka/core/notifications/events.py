from typing import Protocol

from shvatka.core.interfaces.bus import (
    ActionRequestResolved,
    EventRouter,
    NotificationsIssued,
    PushSubscriptionsExpired,
)
from shvatka.core.notifications.interactors import (
    DisableExpiredPushSubscriptionsInteractor,
    IssueNotificationsInteractor,
)


class ActionResolvedInteractor(Protocol):
    async def __call__(self, event: ActionRequestResolved) -> None:
        raise NotImplementedError


router = EventRouter()
# a protocol: each container binds its own implementation
router.register(ActionRequestResolved, ActionResolvedInteractor)  # type: ignore[type-abstract]
router.register(NotificationsIssued, IssueNotificationsInteractor)
router.register(PushSubscriptionsExpired, DisableExpiredPushSubscriptionsInteractor)
