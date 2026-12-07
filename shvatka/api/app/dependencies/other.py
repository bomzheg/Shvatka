from dishka import Provider, Scope, provide

from shvatka.api.app.config.models.main import ApiConfig
from shvatka.api.app.utils.push import WebPushSender
from shvatka.api.app.utils.web_input import (
    ApiInput,
    WebGameLogWriter,
    WebGamePreparer,
    WebGameReleasePublisher,
    WebGameView,
    WebOrgNotifier,
    WebSeasonAnnouncer,
    WebTeamNotifier,
)
from shvatka.core.interfaces.bus import Bus
from shvatka.core.interfaces.current_game import CurrentGameProvider
from shvatka.infrastructure.db.dao.holder import HolderDao
from shvatka.infrastructure.db.dao.rdb.push_subscription import PushSubscriptionDAO


class OtherApiProvider(Provider):
    scope = Scope.REQUEST

    @provide
    def input(self) -> ApiInput:
        return ApiInput()

    @provide
    def push_sender(self, config: ApiConfig, dao: PushSubscriptionDAO, bus: Bus) -> WebPushSender:
        return WebPushSender(config=config.api.push, dao=dao, bus=bus)

    @provide
    def view(self, push_sender: WebPushSender, current_game: CurrentGameProvider) -> WebGameView:
        return WebGameView(push_sender, current_game)

    @provide
    def preparer(self) -> WebGamePreparer:
        return WebGamePreparer()

    @provide
    def log_writer(self) -> WebGameLogWriter:
        return WebGameLogWriter()

    @provide
    def release_publisher(self) -> WebGameReleasePublisher:
        return WebGameReleasePublisher()

    @provide
    def season_announcer(self) -> WebSeasonAnnouncer:
        return WebSeasonAnnouncer()

    @provide
    def org_notifier(self, push_sender: WebPushSender, bus: Bus) -> WebOrgNotifier:
        return WebOrgNotifier(push_sender, bus)

    @provide
    def team_notifier(
        self,
        push_sender: WebPushSender,
        bus: Bus,
        dao: HolderDao,
    ) -> WebTeamNotifier:
        return WebTeamNotifier(
            bus=bus,
            team_players_dao=dao.team_player,
            push_sender=push_sender,
        )
