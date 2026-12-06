import logging
from collections.abc import Collection
from dataclasses import dataclass

from shvatka.core.interfaces.bus import NotificationsIssued, PushSubscriptionsExpired
from shvatka.core.interfaces.identity import IdentityProvider
from shvatka.core.notifications import dto
from shvatka.core.notifications.adapters import (
    ExpiredPushSubscriptionDisabler,
    NotificationMarker,
    NotificationReader,
    NotificationWriter,
)

logger = logging.getLogger(__name__)


@dataclass
class ListNotificationsInteractor:
    dao: NotificationReader

    async def __call__(
        self,
        identity: IdentityProvider,
        *,
        unread_only: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> dto.Page[dto.Notification]:
        player = await identity.get_required_player()
        limit = max(1, min(limit, 100))
        offset = max(0, offset)
        items = await self.dao.get_for_player(
            player.id, unread_only=unread_only, limit=limit, offset=offset
        )
        return dto.Page(
            items=items,
            limit=limit,
            offset=offset,
            filters={"unread_only": unread_only},
        )


@dataclass
class UnreadCountInteractor:
    dao: NotificationReader

    async def __call__(self, identity: IdentityProvider) -> int:
        player = await identity.get_required_player()
        return await self.dao.count_unread(player.id)


@dataclass
class MarkNotificationsReadInteractor:
    dao: NotificationMarker

    async def __call__(
        self, identity: IdentityProvider, notification_ids: Collection[int]
    ) -> None:
        player = await identity.get_required_player()
        await self.dao.mark_read(player.id, notification_ids)
        await self.dao.commit()


@dataclass
class MarkAllNotificationsReadInteractor:
    dao: NotificationMarker

    async def __call__(self, identity: IdentityProvider) -> None:
        player = await identity.get_required_player()
        await self.dao.mark_all_read(player.id)
        await self.dao.commit()


@dataclass
class IssueNotificationsInteractor:
    dao: NotificationWriter

    async def __call__(self, event: NotificationsIssued) -> None:
        if not event.recipient_ids:
            return
        await self.dao.create_for_recipients(
            recipient_ids=event.recipient_ids,
            type_=event.type_,
            severity=event.severity,
            actor_id=event.actor_id,
            payload=event.payload,
        )
        await self.dao.commit()


@dataclass
class DisableExpiredPushSubscriptionsInteractor:
    dao: ExpiredPushSubscriptionDisabler

    async def __call__(self, event: PushSubscriptionsExpired) -> None:
        if not event.endpoints:
            return
        for endpoint in event.endpoints:
            await self.dao.disable_by_endpoint(endpoint)
        await self.dao.commit()
        logger.info("disabled %s expired web push subscriptions", len(event.endpoints))
