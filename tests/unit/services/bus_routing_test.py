from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from shvatka.core.interfaces.bus import Event, EventRouter, ReleasePosted, ReleaseTakenDown
from shvatka.infrastructure.bus.routing import (
    ROUTERS,
    BusSettings,
    EventDispatcher,
    PendingWritesError,
    SessionBus,
)
from shvatka.infrastructure.db.pending_writes import TrackedSession, has_pending_writes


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
    unhandled = [e for e in events if dispatcher.handler_for(e) is None]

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

    await dispatcher.dispatch(first)
    await dispatcher.dispatch(second)

    assert recorder.calls == [first, second]
    assert container.scopes == 2


@pytest.mark.asyncio
async def test_a_handler_of_a_base_event_handles_its_subclasses() -> None:
    class Base(Event):
        pass

    class Derived(Base):
        pass

    router = EventRouter()
    router.register(Base, Recorder)
    recorder = Recorder()
    event = Derived()

    await make_dispatcher(router, {Recorder: recorder}).dispatch(event)

    assert recorder.calls == [event]


@pytest.mark.asyncio
async def test_a_failing_handler_does_not_break_the_sender() -> None:
    router = EventRouter()
    router.register(ReleasePosted, Failing)

    # infrastructure writes are best-effort: the view that submitted goes on
    await make_dispatcher(router, {Failing: Failing()}).dispatch(
        ReleasePosted(game_id=7, messages=())
    )


@pytest.mark.asyncio
async def test_an_event_without_handler_is_dropped() -> None:
    await make_dispatcher(EventRouter(), {}).dispatch(ReleaseTakenDown(game_id=7))


class Model(DeclarativeBase):
    pass


class Row(Model):
    __tablename__ = "rows"
    id: Mapped[int] = mapped_column(primary_key=True)
    value: Mapped[str]


@pytest.fixture
def session_factory() -> sessionmaker[TrackedSession]:
    engine = create_engine("sqlite://")
    Model.metadata.create_all(engine)
    return sessionmaker(engine, class_=TrackedSession, autoflush=False)


def test_pending_writes_cover_flushed_and_unflushed_rows(
    session_factory: sessionmaker[TrackedSession],
) -> None:
    with session_factory() as session:
        session.add(Row(id=1, value="a"))
        assert has_pending_writes(session)
        session.flush()
        assert has_pending_writes(session)
        session.commit()
        assert not has_pending_writes(session)


def test_a_read_is_not_a_pending_write(session_factory: sessionmaker[TrackedSession]) -> None:
    with session_factory() as session:
        session.add(Row(id=1, value="a"))
        session.commit()
        row = session.get(Row, 1)
        assert row is not None
        assert session.in_transaction()
        assert not has_pending_writes(session)
        row.value = "b"
        assert has_pending_writes(session)
        session.rollback()
        assert not has_pending_writes(session)


def test_a_savepoint_does_not_end_pending_writes(
    session_factory: sessionmaker[TrackedSession],
) -> None:
    with session_factory() as session:
        session.add(Row(id=1, value="a"))
        session.flush()
        with session.begin_nested():
            session.add(Row(id=2, value="b"))
        assert has_pending_writes(session)


class FakeAsyncSession:
    def __init__(self, sync_session: TrackedSession) -> None:
        self.sync_session = sync_session


@pytest.mark.asyncio
async def test_submit_before_commit_fails_when_strict(
    session_factory: sessionmaker[TrackedSession],
) -> None:
    router = EventRouter()
    router.register(ReleaseTakenDown, Recorder)
    recorder = Recorder()
    with session_factory() as session:
        bus = SessionBus(
            dispatcher=make_dispatcher(router, {Recorder: recorder}),
            session=FakeAsyncSession(session),
            settings=BusSettings(fail_on_pending_writes=True),
        )
        session.add(Row(id=1, value="a"))
        session.flush()

        with pytest.raises(PendingWritesError):
            await bus.submit(ReleaseTakenDown(game_id=7))
        session.commit()
        await bus.submit(ReleaseTakenDown(game_id=7))

    assert recorder.calls == [ReleaseTakenDown(game_id=7)]


@pytest.mark.asyncio
async def test_submit_before_commit_only_warns_by_default(
    session_factory: sessionmaker[TrackedSession],
) -> None:
    router = EventRouter()
    router.register(ReleaseTakenDown, Recorder)
    recorder = Recorder()
    with session_factory() as session:
        bus = SessionBus(
            dispatcher=make_dispatcher(router, {Recorder: recorder}),
            session=FakeAsyncSession(session),
            settings=BusSettings(),
        )
        session.add(Row(id=1, value="a"))

        await bus.submit(ReleaseTakenDown(game_id=7))

    assert recorder.calls == [ReleaseTakenDown(game_id=7)]
