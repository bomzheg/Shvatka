import logging
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from dishka import AsyncContainer, Provider, Scope, provide
from sqlalchemy.ext.asyncio import AsyncSession

from shvatka.core.games.events import router as games_router
from shvatka.core.interfaces.bus import Bus, Event, EventHandler, EventRouter
from shvatka.core.notifications.events import router as notifications_router
from shvatka.core.players.events import router as players_router
from shvatka.infrastructure.db.pending_writes import has_pending_writes

logger = logging.getLogger(__name__)

ROUTERS = (games_router, notifications_router, players_router)


class PendingWritesError(RuntimeError):
    pass


class EventDispatcher:
    def __init__(self, container: AsyncContainer, routers: Iterable[EventRouter]) -> None:
        self.container = container
        self.handlers: dict[type[Event], type[EventHandler[Any]]] = {}
        for router in routers:
            for event, handler in router.handlers.items():
                if event in self.handlers:
                    raise ValueError(f"{event.__name__} has a handler in two routers")
                self.handlers[event] = handler

    def handler_for(self, event: type[Event]) -> type[EventHandler[Any]] | None:
        for type_ in event.__mro__:
            if handler := self.handlers.get(type_):
                return handler
        return None

    async def dispatch(self, event: Event) -> None:
        handler_type = self.handler_for(type(event))
        if handler_type is None:
            logger.warning("no handler for event %s", event)
            return
        try:
            # a scope of its own: the handler commits, and must not commit the caller's work
            async with self.container() as container:
                handler = await container.get(handler_type)
                await handler(event)
        except Exception as e:  # event writes are best-effort
            logger.exception("error while processing event %s", event, exc_info=e)


@dataclass(frozen=True, slots=True)
class BusSettings:
    fail_on_pending_writes: bool = False


@dataclass(kw_only=True)
class SessionBus(Bus):
    dispatcher: EventDispatcher
    session: AsyncSession
    settings: BusSettings

    async def submit(self, event: Event) -> None:
        if has_pending_writes(self.session.sync_session):
            if self.settings.fail_on_pending_writes:
                raise PendingWritesError(f"{event} submitted before the caller's commit")
            logger.warning("event %s submitted before the caller's commit", event)
        await self.dispatcher.dispatch(event)


class BusProvider(Provider):
    scope = Scope.APP

    bus = provide(SessionBus, provides=Bus, scope=Scope.REQUEST)

    @provide
    def settings(self) -> BusSettings:
        return BusSettings()

    @provide
    def dispatcher(self, container: AsyncContainer) -> EventDispatcher:
        return EventDispatcher(container, ROUTERS)
