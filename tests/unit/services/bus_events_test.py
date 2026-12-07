from typing import Any

import pytest

from shvatka.core.games.release_interactors import (
    ClearReleasePostInteractor,
    SaveReleasePostInteractor,
)
from shvatka.core.interfaces.bus import (
    NotificationsIssued,
    ReleasePosted,
    ReleaseTakenDown,
)
from shvatka.core.models import dto
from shvatka.core.models.enums.notification import NotificationSeverity, NotificationType
from shvatka.core.notifications.interactors import IssueNotificationsInteractor

POSTED = (dto.BotMessage(chat_id=-100, message_id=1), dto.BotMessage(chat_id=-100, message_id=2))


class FakeReleasePostDao:
    def __init__(self) -> None:
        self.posts: dict[int, list[dto.BotMessage] | None] = {}
        self.commits = 0

    async def save_release_post(self, game_id: int, messages: list[dto.BotMessage]) -> None:
        self.posts[game_id] = messages

    async def clear_release_post(self, game_id: int) -> None:
        self.posts[game_id] = None

    async def commit(self) -> None:
        self.commits += 1


class FakeNotificationDao:
    def __init__(self) -> None:
        self.created: list[dict[str, Any]] = []
        self.commits = 0

    async def create_for_recipients(self, **kwargs: Any) -> None:
        self.created.append(kwargs)

    async def commit(self) -> None:
        self.commits += 1


@pytest.mark.asyncio
async def test_release_post_is_remembered_in_its_own_commit() -> None:
    dao = FakeReleasePostDao()

    await SaveReleasePostInteractor(dao=dao)(ReleasePosted(game_id=7, messages=POSTED))

    assert dao.posts[7] == list(POSTED)
    assert dao.commits == 1


@pytest.mark.asyncio
async def test_release_post_is_forgotten_in_its_own_commit() -> None:
    dao = FakeReleasePostDao()
    dao.posts[7] = list(POSTED)

    await ClearReleasePostInteractor(dao=dao)(ReleaseTakenDown(game_id=7))

    assert dao.posts[7] is None
    assert dao.commits == 1


@pytest.mark.asyncio
async def test_notifications_without_recipients_write_nothing() -> None:
    dao = FakeNotificationDao()
    event = NotificationsIssued(
        recipient_ids=frozenset(),
        type_=NotificationType.org_added,
        severity=NotificationSeverity.normal,
        actor_id=None,
    )

    await IssueNotificationsInteractor(dao=dao)(event)

    assert dao.created == []
    assert dao.commits == 0
