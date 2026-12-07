from collections.abc import Collection
from datetime import timedelta
from types import SimpleNamespace

import pytest

from shvatka.api.app.utils.push import PushMessage, PushUrgency
from shvatka.api.app.utils.web_input import WebOrgNotifier
from shvatka.core.interfaces.bus import Event, NotificationsIssued
from shvatka.core.notifications.interactors import IssueNotificationsInteractor
from shvatka.core.views.game import LevelTestCompleted, LevelUp, NewOrg


class FakePushSender:
    def __init__(self) -> None:
        self.calls: list[tuple[set[int], PushMessage]] = []

    async def send_to_players(self, player_ids: Collection[int], message: PushMessage) -> None:
        self.calls.append((set(player_ids), message))


class FakeNotificationDao:
    def __init__(self) -> None:
        self.created: list[dict] = []
        self.commits = 0

    async def create_for_recipients(self, **kwargs) -> None:
        self.created.append(kwargs)

    async def commit(self) -> None:
        self.commits += 1


class NotificationsBus:
    """Runs the real handler, as `InMemoryBus` does for `NotificationsIssued`."""

    def __init__(self, dao: FakeNotificationDao) -> None:
        self.handler = IssueNotificationsInteractor(dao=dao)

    async def submit(self, event: Event) -> None:
        assert isinstance(event, NotificationsIssued)
        await self.handler(event)


def _org(player_id: int):
    return SimpleNamespace(player=SimpleNamespace(id=player_id, name_mention="org"))


def _data(message: PushMessage) -> dict:
    assert message.data is not None
    return message.data


@pytest.mark.asyncio
async def test_level_up_pushes_to_all_orgs() -> None:
    sender = FakePushSender()
    notifier = WebOrgNotifier(sender, NotificationsBus(FakeNotificationDao()))
    team = SimpleNamespace(id=7, name="Gryffindor")
    level = SimpleNamespace(db_id=3, name_id="lvl-1", number_in_game=0)
    event = LevelUp(orgs_list=[_org(1), _org(2)], team=team, new_level=level)

    await notifier.notify(event)

    assert len(sender.calls) == 1
    player_ids, message = sender.calls[0]
    assert player_ids == {1, 2}
    assert "Gryffindor" in message.body
    assert "1" in message.body  # number_in_game + 1
    assert _data(message)["kind"] == "org_level_up"


@pytest.mark.asyncio
async def test_level_up_uses_name_id_without_number() -> None:
    sender = FakePushSender()
    notifier = WebOrgNotifier(sender, NotificationsBus(FakeNotificationDao()))
    team = SimpleNamespace(id=7, name="Gryffindor")
    level = SimpleNamespace(db_id=3, name_id="secret-lvl", number_in_game=None)
    event = LevelUp(orgs_list=[_org(1)], team=team, new_level=level)

    await notifier.notify(event)

    _, message = sender.calls[0]
    assert "secret-lvl" in message.body


@pytest.mark.asyncio
async def test_new_org_pushes_to_all_orgs() -> None:
    sender = FakePushSender()
    notification_dao = FakeNotificationDao()
    notifier = WebOrgNotifier(sender, NotificationsBus(notification_dao))
    game = SimpleNamespace(id=5, name="My Game")
    new_org = SimpleNamespace(id=9, player=SimpleNamespace(id=42, name_mention="newbie"))
    event = NewOrg(orgs_list=[_org(1), _org(2)], game=game, org=new_org)

    await notifier.notify(event)

    player_ids, message = sender.calls[0]
    assert player_ids == {1, 2}
    assert "My Game" in message.body
    assert "newbie" in message.body
    assert _data(message)["kind"] == "new_org"

    # the new_org notification is persisted to orgs + the newly added org
    assert notification_dao.commits == 1
    assert len(notification_dao.created) == 1
    persisted = notification_dao.created[0]
    assert persisted["recipient_ids"] == {1, 2, 42}
    assert persisted["type_"].name == "org_added"


@pytest.mark.asyncio
async def test_level_test_completed_pushes_to_all_orgs() -> None:
    sender = FakePushSender()
    notifier = WebOrgNotifier(sender, NotificationsBus(FakeNotificationDao()))
    tester = SimpleNamespace(player=SimpleNamespace(id=42, name_mention="tester"))
    suite = SimpleNamespace(level=SimpleNamespace(name_id="lvl-1"), tester=tester)
    result = SimpleNamespace(td=timedelta(minutes=2, seconds=5))
    event = LevelTestCompleted(orgs_list=[_org(1)], suite=suite, result=result)

    await notifier.notify(event)

    player_ids, message = sender.calls[0]
    assert player_ids == {1}
    assert "tester" in message.body
    assert "2 минут 5 с" in message.body
    assert _data(message)["kind"] == "level_test_completed"


@pytest.mark.asyncio
async def test_org_pushes_keep_the_in_game_defaults() -> None:
    sender = FakePushSender()
    notifier = WebOrgNotifier(sender, NotificationsBus(FakeNotificationDao()))
    team = SimpleNamespace(id=7, name="Gryffindor")
    level = SimpleNamespace(db_id=3, name_id="lvl-1", number_in_game=0)
    event = LevelUp(orgs_list=[_org(1)], team=team, new_level=level)

    await notifier.notify(event)

    _, message = sender.calls[0]
    assert message.urgency == PushUrgency.normal
    assert message.ttl == 10 * 60
