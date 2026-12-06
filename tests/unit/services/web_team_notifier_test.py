from collections.abc import Collection
from types import SimpleNamespace

import pytest

from shvatka.api.app.utils.push import PushMessage, PushUrgency
from shvatka.api.app.utils.web_input import WebTeamNotifier
from shvatka.core.interfaces.bus import Event, NotificationsIssued
from shvatka.core.notifications.interactors import IssueNotificationsInteractor
from shvatka.core.views.team import (
    CaptainChanged,
    PlayerJoinedTeam,
    PlayerLeftTeam,
    TeamRenamed,
)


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


class FakeTeamPlayersDao:
    def __init__(self, player_ids: list[int]) -> None:
        self._players = [SimpleNamespace(player=SimpleNamespace(id=pid)) for pid in player_ids]

    async def get_players(self, team):
        return self._players


def _player(pid: int, name: str = "player"):
    return SimpleNamespace(id=pid, name_mention=name)


def _team(team_id: int = 7, name: str = "Gryffindor"):
    return SimpleNamespace(id=team_id, name=name)


@pytest.mark.asyncio
async def test_player_joined_persists_and_pushes_to_members() -> None:
    sender = FakePushSender()
    notification_dao = FakeNotificationDao()
    # after join the team has members {10 (existing), 42 (joined)}
    notifier = WebTeamNotifier(
        NotificationsBus(notification_dao), FakeTeamPlayersDao([10, 42]), sender
    )
    event = PlayerJoinedTeam(team=_team(), actor=_player(10, "cap"), invited=_player(42, "newbie"))

    await notifier.notify(event)

    assert notification_dao.commits == 1
    persisted = notification_dao.created[0]
    assert persisted["recipient_ids"] == {10, 42}
    assert persisted["type_"].name == "player_joined_team"
    assert persisted["actor_id"] == 10
    assert persisted["payload"]["player_id"] == 42

    player_ids, message = sender.calls[0]
    assert player_ids == {10, 42}
    assert message.data is not None
    assert message.data["kind"] == "player_joined_team"


@pytest.mark.asyncio
async def test_player_left_persists_to_remaining_members() -> None:
    sender = FakePushSender()
    notification_dao = FakeNotificationDao()
    # after leave only {10} remains; removed player 42 not in the list
    notifier = WebTeamNotifier(
        NotificationsBus(notification_dao), FakeTeamPlayersDao([10]), sender
    )
    event = PlayerLeftTeam(team=_team(), actor=_player(10, "cap"), removed=_player(42, "gone"))

    await notifier.notify(event)

    persisted = notification_dao.created[0]
    assert persisted["recipient_ids"] == {10}
    assert persisted["type_"].name == "player_left_team"
    assert persisted["payload"]["player_id"] == 42


@pytest.mark.asyncio
async def test_captain_changed_persists_to_every_member() -> None:
    sender = FakePushSender()
    notification_dao = FakeNotificationDao()
    notifier = WebTeamNotifier(
        NotificationsBus(notification_dao), FakeTeamPlayersDao([10, 42]), sender
    )
    event = CaptainChanged(
        team=_team(),
        actor=_player(10, "cap"),
        new_captain=_player(42, "heir"),
        old_captain=_player(10, "cap"),
    )

    await notifier.notify(event)

    persisted = notification_dao.created[0]
    assert persisted["recipient_ids"] == {10, 42}
    assert persisted["type_"].name == "team_captain_changed"
    assert persisted["payload"]["player_id"] == 42
    assert persisted["payload"]["old_captain_id"] == 10
    assert persisted["severity"].name == "important"

    player_ids, message = sender.calls[0]
    assert player_ids == {10, 42}
    assert message.data is not None
    assert message.data["kind"] == "team_captain_changed"


@pytest.mark.asyncio
async def test_no_recipients_no_calls() -> None:
    sender = FakePushSender()
    notification_dao = FakeNotificationDao()
    notifier = WebTeamNotifier(NotificationsBus(notification_dao), FakeTeamPlayersDao([]), sender)
    event = PlayerLeftTeam(team=_team(), actor=_player(10), removed=_player(42))

    await notifier.notify(event)

    assert notification_dao.created == []
    assert notification_dao.commits == 0
    assert sender.calls == []


@pytest.mark.asyncio
async def test_team_pushes_keep_for_a_day() -> None:
    sender = FakePushSender()
    notifier = WebTeamNotifier(
        NotificationsBus(FakeNotificationDao()), FakeTeamPlayersDao([10, 42]), sender
    )
    team = _team()

    for event in (
        PlayerJoinedTeam(team=team, actor=_player(10), invited=_player(42)),
        PlayerLeftTeam(team=team, actor=_player(10), removed=_player(42)),
        CaptainChanged(
            team=team, actor=_player(10), new_captain=_player(42), old_captain=_player(10)
        ),
        TeamRenamed(team=team, actor=_player(10), old_name="Ravenclaw"),
    ):
        await notifier.notify(event)

    assert len(sender.calls) == 4
    assert {message.ttl for _, message in sender.calls} == {24 * 60 * 60}


@pytest.mark.asyncio
async def test_team_news_is_not_worth_waking_a_sleeping_phone() -> None:
    sender = FakePushSender()
    notifier = WebTeamNotifier(
        NotificationsBus(FakeNotificationDao()), FakeTeamPlayersDao([10]), sender
    )

    await notifier.notify(PlayerJoinedTeam(team=_team(), actor=_player(10), invited=_player(42)))

    _, message = sender.calls[0]
    assert message.urgency == PushUrgency.normal
