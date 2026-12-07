from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import pytest

from shvatka.core.interfaces.bus import Event, EventRouter, ReleasePosted, ReleaseTakenDown
from shvatka.infrastructure.bus.routing import ROUTERS, EventDispatcher


class Recorder:
    def __init__(self) -> None:
        self.calls: list[Event] = []

    async def __call__(self, event: Event) -> None:
        self.calls.append(event)


class Failing:
    async def __call__(self, event: Event) -> None:
        raise RuntimeError("db is down")


class FakeContainer:
    """Stands for the app container: every `()` is a fresh request scope."""

    def __init__(self, handlers: dict[type, Any]) -> None:
        self.handlers = handlers
        self.scopes = 0

    @asynccontextmanager
    async def __call__(self) -> AsyncIterator["FakeContainer"]:
        self.scopes += 1
        yield self

    async def get(self, type_: type) -> Any:
        return self.handlers[type_]


def all_subclasses(cls: type) -> set[type]:
    return {sub for direct in cls.__subclasses__() for sub in {direct, *all_subclasses(direct)}}


def make_dispatcher(router: EventRouter, handlers: dict[type, Any]) -> EventDispatcher:
    return EventDispatcher(FakeContainer(handlers), [router])


def test_every_event_has_exactly_one_handler() -> None:
    dispatcher = EventDispatcher(None, ROUTERS)

    events = [e for e in all_subclasses(Event) if e.__module__.startswith("shvatka.")]
    unhandled = [e for e in events if e not in dispatcher.handlers]

    assert events

    assert unhandled == []


def test_an_event_cannot_have_two_handlers() -> None:
    router = EventRouter()
    router.register(ReleasePosted, Recorder)

    with pytest.raises(ValueError, match="ReleasePosted"):
        router.register(ReleasePosted, Recorder)
    other = EventRouter()
    other.register(ReleasePosted, Recorder)
    with pytest.raises(ValueError, match="ReleasePosted"):
        EventDispatcher(None, [router, other])


@pytest.mark.asyncio
async def test_each_event_is_handled_in_a_scope_of_its_own() -> None:
    router = EventRouter()
    router.register(ReleasePosted, Recorder)
    recorder = Recorder()
    container = FakeContainer({Recorder: recorder})
    dispatcher = EventDispatcher(container, [router])
    first = ReleasePosted(game_id=1, messages=())
    second = ReleasePosted(game_id=2, messages=())

    await dispatcher.submit(first)
    await dispatcher.submit(second)

    assert recorder.calls == [first, second]
    assert container.scopes == 2


@pytest.mark.asyncio
async def test_a_failing_handler_does_not_break_the_sender() -> None:
    router = EventRouter()
    router.register(ReleasePosted, Failing)

    # infrastructure writes are best-effort: the view that submitted goes on
    await make_dispatcher(router, {Failing: Failing()}).submit(
        ReleasePosted(game_id=7, messages=())
    )


@pytest.mark.asyncio
async def test_an_event_without_handler_is_dropped() -> None:
    await make_dispatcher(EventRouter(), {}).submit(ReleaseTakenDown(game_id=7))
