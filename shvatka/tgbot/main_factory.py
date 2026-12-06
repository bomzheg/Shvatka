import logging
from collections.abc import AsyncIterable

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.base import BaseEventIsolation, BaseStorage
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.storage.redis import DefaultKeyBuilder, RedisEventIsolation, RedisStorage
from aiogram.types import TelegramObject
from aiogram_dialog import BgManagerFactory
from aiogram_dialog.api.protocols import MessageManagerProtocol
from aiogram_dialog.manager.message_manager import MessageManager
from dishka import (
    STRICT_VALIDATION,
    AnyOf,
    AsyncContainer,
    Provider,
    Scope,
    from_context,
    make_async_container,
    provide,
)
from dishka.integrations.aiogram import AiogramMiddlewareData, setup_dishka
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from shvatka.common.factory import TelegraphProvider
from shvatka.core.interfaces.bus import Bus
from shvatka.core.interfaces.clients.file_storage import FileStorage
from shvatka.core.interfaces.identity import IdentityProvider
from shvatka.core.interfaces.nursery import Nursery
from shvatka.core.views.game import (
    GameLogWriter,
    GameReleasePublisher,
    GameView,
    GameViewPreparer,
    OrgNotifier,
    ViewSender,
)
from shvatka.core.views.level import LevelView
from shvatka.core.views.season import SeasonAnnouncer
from shvatka.core.views.team import TeamNotifier
from shvatka.infrastructure.bus.in_memory import UsedOneTimeTokenInteractor
from shvatka.infrastructure.db.config.models.storage import StorageConfig, StorageType
from shvatka.infrastructure.db.dao import FileInfoDao
from shvatka.infrastructure.db.dao.holder import HolderDao
from shvatka.infrastructure.db.factory import (
    create_redis,
)
from shvatka.infrastructure.di import get_providers
from shvatka.infrastructure.picture import ResultsPainter
from shvatka.tgbot.config.models.bot import BotConfig, TgClientConfig
from shvatka.tgbot.config.models.main import TgBotConfig
from shvatka.tgbot.handlers import setup_handlers
from shvatka.tgbot.middlewares import setup_middlewares
from shvatka.tgbot.services.bot_rights import BotRights
from shvatka.tgbot.services.identity import TgBotIdentityProvider
from shvatka.tgbot.services.member_tags import MemberTagger
from shvatka.tgbot.services.used_one_time_token import UsedOneTimeTokenInteractorImpl
from shvatka.tgbot.tasks import NurseryViewSender
from shvatka.tgbot.username_resolver.user_getter import UserGetter
from shvatka.tgbot.utils.router import print_router_tree
from shvatka.tgbot.views.game import BotOrgNotifier, BotView, GameBotLog
from shvatka.tgbot.views.game_release import GameBotReleasePublisher
from shvatka.tgbot.views.hint_factory.hint_content_resolver import HintContentResolver
from shvatka.tgbot.views.hint_factory.hint_parser import HintParser
from shvatka.tgbot.views.hint_sender import HintSender
from shvatka.tgbot.views.level_testing import LevelBotView
from shvatka.tgbot.views.pinner import MessagePinner
from shvatka.tgbot.views.results.rich import ResultsRichSender
from shvatka.tgbot.views.season import BotSeasonAnnouncer
from shvatka.tgbot.views.team import BotTeamNotifier

logger = logging.getLogger(__name__)


def create_dishka(paths_env: str) -> AsyncContainer:
    return make_async_container(
        *get_bot_providers(paths_env), validation_settings=STRICT_VALIDATION
    )


def get_bot_providers(paths_env: str) -> list[Provider]:
    return [
        *get_providers(paths_env),
        *get_bot_specific_providers(),
        *get_bot_only_providers(),
    ]


def get_bot_specific_providers() -> list[Provider]:
    return [
        DpProvider(),
        DialogManagerProvider(),
        TelegraphProvider(),
        GameToolsProvider(),
        UserGetterProvider(),
        BotIdpProvider(),
    ]


def get_bot_only_providers() -> list[Provider]:
    return [
        BotOnlyProvider(),
    ]


class DialogManagerProvider(Provider):
    scope = Scope.APP

    @provide
    def get_manager(self) -> MessageManagerProtocol:
        return MessageManager()


class DpProvider(Provider):
    scope = Scope.APP

    def __init__(self) -> None:
        super().__init__()
        self.dp: Dispatcher | None = None
        self.bg_manager_factory: BgManagerFactory | None = None  # type: ignore[assignment]

    @provide
    def create_dispatcher(
        self,
        dishka: AsyncContainer,
        event_isolation: BaseEventIsolation,
        config: TgBotConfig,
        storage: BaseStorage,
        message_manager: MessageManagerProtocol,
    ) -> Dispatcher:
        dp = Dispatcher(
            storage=storage,
            events_isolation=event_isolation,
        )
        self.dp = dp
        bg_manager_factory = setup_handlers(dp, config, message_manager)
        self.bg_manager_factory = bg_manager_factory  # type: ignore[assignment]
        setup_dishka(container=dishka, router=dp)
        setup_middlewares(dp=dp)
        logger.info("Configured bot routers \n%s", print_router_tree(dp))
        return dp

    @provide
    def bg_manager_factory(self, dp: Dispatcher) -> BgManagerFactory:
        if self.bg_manager_factory is None:
            raise RuntimeError(f"{self.bg_manager_factory} {self.dp} {dp}")
        return self.bg_manager_factory  # type: ignore[return-value]

    @provide
    def create_storage(self, config: StorageConfig) -> BaseStorage:
        logger.info("creating storage for type %s", config.type_)
        match config.type_:
            case StorageType.memory:
                return MemoryStorage()
            case StorageType.redis:
                if config.redis is None:
                    raise ValueError("you have to specify redis config for use redis storage")
                return RedisStorage(
                    create_redis(config.redis), key_builder=DefaultKeyBuilder(with_destiny=True)
                )
            case _:
                raise NotImplementedError

    @provide
    def get_event_isolation(self, redis: Redis) -> BaseEventIsolation:
        return RedisEventIsolation(redis)

    used_one_time_token_interactor = provide(
        UsedOneTimeTokenInteractorImpl, provides=UsedOneTimeTokenInteractor, scope=Scope.REQUEST
    )


class UserGetterProvider(Provider):
    scope = Scope.APP

    @provide
    async def get_user_getter(self, tg_client_config: TgClientConfig) -> AsyncIterable[UserGetter]:
        async with UserGetter(tg_client_config) as user_getter:
            yield user_getter


class BotIdpProvider(Provider):
    scope = Scope.REQUEST
    event = from_context(TelegramObject)
    aiogram_data = from_context(AiogramMiddlewareData)
    bot_idp = provide(TgBotIdentityProvider)


class BotOnlyProvider(Provider):
    scope = Scope.REQUEST

    @provide
    def get_idp(self, idp: TgBotIdentityProvider) -> IdentityProvider:
        return idp

    @provide
    def get_game_view(self, bot_game_view: BotView) -> AnyOf[GameViewPreparer, GameView]:
        return bot_game_view

    @provide
    def view_sender(self, nursery: Nursery) -> ViewSender:
        return NurseryViewSender(nursery)

    @provide
    def get_team_notifier(self, notifier: BotTeamNotifier) -> TeamNotifier:
        return notifier

    @provide
    def get_org_notifier(self, notifier: BotOrgNotifier) -> OrgNotifier:
        return notifier

    @provide
    def get_game_log(self, game_log: GameBotLog) -> GameLogWriter:
        return game_log

    @provide
    def get_release_publisher(self, publisher: GameBotReleasePublisher) -> GameReleasePublisher:
        return publisher

    @provide
    def get_season_announcer(self, announcer: BotSeasonAnnouncer) -> SeasonAnnouncer:
        return announcer


class GameToolsProvider(Provider):
    @provide(scope=Scope.REQUEST)
    def get_hint_content_resolver(
        self, dao: HolderDao, file_storage: FileStorage
    ) -> HintContentResolver:
        return HintContentResolver(dao=dao.file_info, file_storage=file_storage)

    @provide(scope=Scope.REQUEST)
    def get_bot_team_notifier(
        self, bot: Bot, tagger: MemberTagger, dao: HolderDao
    ) -> BotTeamNotifier:
        return BotTeamNotifier(bot=bot, tagger=tagger, team_players_dao=dao.team_player)

    @provide(scope=Scope.APP)
    def get_bot_rights(self, bot: Bot) -> BotRights:
        return BotRights(bot=bot)

    @provide(scope=Scope.REQUEST)
    def get_bot_game_log(self, bot: Bot, config: BotConfig) -> GameBotLog:
        return GameBotLog(bot=bot, log_chat_id=config.game_log_chat)

    @provide(scope=Scope.REQUEST)
    def get_bot_season_announcer(
        self, bot: Bot, rights: BotRights, config: BotConfig
    ) -> BotSeasonAnnouncer:
        return BotSeasonAnnouncer(bot=bot, rights=rights, log_chat_id=config.game_log_chat)

    @provide(scope=Scope.REQUEST)
    async def get_hint_sender(
        self,
        bot: Bot,
        resolver: HintContentResolver,
        pool: async_sessionmaker[AsyncSession],
    ) -> AsyncIterable[HintSender]:
        # dedicated session so renewed file_ids are committed in their own
        # transaction, independently of the request-scoped HolderDao session
        async with pool() as session:
            yield HintSender(
                bot=bot,
                resolver=resolver,
                file_info_dao=FileInfoDao(session),
            )

    @provide(scope=Scope.REQUEST)
    def get_release_publisher(
        self,
        bot: Bot,
        hint_sender: HintSender,
        resolver: HintContentResolver,
        dao: HolderDao,
        bus: Bus,
        config: BotConfig,
    ) -> GameBotReleasePublisher:
        return GameBotReleasePublisher(
            bot=bot,
            hint_sender=hint_sender,
            resolver=resolver,
            dao=dao.game,
            bus=bus,
            log_chat_id=config.game_log_chat,
        )

    message_pinner = provide(MessagePinner, scope=Scope.REQUEST)
    member_tagger = provide(MemberTagger, scope=Scope.REQUEST)
    get_bot_game_view = provide(BotView, scope=Scope.REQUEST)
    get_bot_org_notifier = provide(BotOrgNotifier, scope=Scope.REQUEST)
    level_bot_view = provide(LevelBotView, scope=Scope.REQUEST, provides=LevelView)
    hint_parser = provide(HintParser, scope=Scope.REQUEST)
    results_painter = provide(ResultsPainter, scope=Scope.REQUEST)
    results_rich_sender = provide(ResultsRichSender, scope=Scope.REQUEST)


def resolve_update_types(dp: Dispatcher) -> list[str]:
    types = dp.resolve_used_update_types(skip_events={"aiogd_update"})
    # my_chat_member is processed by BotRightsMiddleware, aiogram resolves handlers only
    if "my_chat_member" not in types:
        types.append("my_chat_member")
    return types
