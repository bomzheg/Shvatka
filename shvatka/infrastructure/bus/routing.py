import logging
from collections.abc import Iterable
from typing import Any

from dishka import AsyncContainer, Provider, Scope, provide

from shvatka.core.games.events import router as games_router
from shvatka.core.interfaces.bus import Bus, Event, EventHandler, EventRouter
from shvatka.core.notifications.events import router as notifications_router
from shvatka.core.players.events import router as players_router

logger = logging.getLogger(__name__)

ROUTERS = (games_router, notifications_router, players_router)


class EventDispatcher(Bus):
    def __init__(self, container: AsyncContainer, routers: Iterable[EventRouter]) -> None:
        self.container = container
        self.handlers: dict[type[Event], type[EventHandler[Any]]] = {}
        for router in routers:
            for event, handler in router.handlers.items():
                if event in self.handlers:
                    raise ValueError(f"{event.__name__} has a handler in two routers")
                self.handlers[event] = handler

    async def submit(self, event: Event) -> None:
        handler_type = self.handlers.get(type(event))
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


class BusProvider(Provider):
    scope = Scope.APP

    @provide
    def bus(self, container: AsyncContainer) -> Bus:
        return EventDispatcher(container, ROUTERS)
