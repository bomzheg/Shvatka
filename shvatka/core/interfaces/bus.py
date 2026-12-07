from dataclasses import dataclass, field
from typing import Any, Protocol

from shvatka.core.models import dto
from shvatka.core.models.enums.notification import NotificationSeverity, NotificationType


@dataclass(kw_only=True, frozen=True, slots=True)
class Event:
    pass


@dataclass(kw_only=True, frozen=True, slots=True)
class OneTimeTokenUsed(Event):
    player_id: int


@dataclass(kw_only=True, frozen=True, slots=True)
class ActionRequestResolved(Event):
    request_id: int


@dataclass(kw_only=True, frozen=True, slots=True)
class NotificationsIssued(Event):
    recipient_ids: frozenset[int]
    type_: NotificationType
    severity: NotificationSeverity
    actor_id: int | None
    payload: dict[str, Any] = field(default_factory=dict, hash=False)


@dataclass(kw_only=True, frozen=True, slots=True)
class ReleasePosted(Event):
    game_id: int
    messages: tuple[dto.BotMessage, ...]


@dataclass(kw_only=True, frozen=True, slots=True)
class ReleaseTakenDown(Event):
    game_id: int


@dataclass(kw_only=True, frozen=True, slots=True)
class PushSubscriptionsExpired(Event):
    endpoints: tuple[str, ...]


class EventHandler[E: Event](Protocol):
    async def __call__(self, event: E) -> None:
        raise NotImplementedError


class EventRouter:
    def __init__(self) -> None:
        self.handlers: dict[type[Event], type[EventHandler[Any]]] = {}

    def register[E: Event](self, event: type[E], handler: type[EventHandler[E]]) -> None:
        if event in self.handlers:
            raise ValueError(f"{event.__name__} already has a handler")
        self.handlers[event] = handler


class Bus(Protocol):
    async def submit(self, event: Event) -> None:
        pass
