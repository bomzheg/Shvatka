from adaptix import Retort
from aiogram import Bot
from dishka import Provider, Scope, provide

from shvatka.common import Config
from shvatka.common.url_factory import UrlFactory
from shvatka.core.files.adapters import FileGarbageCollectorDao
from shvatka.core.files.interactors import CollectFileGarbageInteractor
from shvatka.core.games.adapters import (
    AdminGameScenarioEditor,
    AdminGameStatusChanger,
    AdminLevelResender,
    GameFileReader,
    GameKeysReader,
    GameNameEditor,
    GamePlayDao,
    GameReleaseEditor,
    GameReleaseReader,
    GameStatReader,
)
from shvatka.core.games.admin_interactors import (
    AdminChangeGameStatusInteractor,
    AdminGamesListInteractor,
    AdminGameWideReaderInteractor,
    AdminResendCurrentLevelInteractor,
    AdminUpdateGameScenarioInteractor,
    AdminUploadGameFileInteractor,
)
from shvatka.core.games.draft_interactors import (
    DiscardGameDraftInteractor,
    GetGameDraftInteractor,
    SaveGameDraftInteractor,
)
from shvatka.core.games.editor_interactors import (
    ChangeGameScenarioInteractor,
    ChangeGameStatusInteractor,
    CreateGameInteractor,
    DeleteGameFileInteractor,
    EditGameWideInteractor,
    ExportGameZipInteractor,
    GameWideReaderInteractor,
    ImportGameZipInteractor,
    MyGameInteractor,
    MyGamesInteractor,
    PlanGameStartInteractor,
    RenameGameFileInteractor,
    RenameGameInteractor,
    UploadGameFileInteractor,
)
from shvatka.core.games.interactors import (
    CheckKeyInteractor,
    GameFileReaderInteractor,
    GameKeysReaderInteractor,
    GamePlayReaderInteractor,
    GamePlayRoleReader,
    GamePlayTimerInteractor,
    GameResultsFileInteractor,
    GameStatReaderInteractor,
    PassedLevelsReaderInteractor,
)
from shvatka.core.games.org_interactors import (
    AddGameOrgInteractor,
    ChangeOrgPermissionInteractor,
    ListGameOrgsInteractor,
    RemoveGameOrgInteractor,
)
from shvatka.core.games.release_interactors import (
    ClearReleasePostInteractor,
    DeleteGameReleaseInteractor,
    GetGameReleaseInteractor,
    SaveGameReleaseInteractor,
    SaveReleasePostInteractor,
)
from shvatka.core.interfaces.bus import Bus
from shvatka.core.interfaces.clients.file_storage import FileGateway, FileStorage
from shvatka.core.interfaces.current_game import CurrentGameProvider
from shvatka.core.interfaces.dal.complex import (
    GamePackager,
    GameScenarioEditor,
    GameStatusChanger,
    TeamMerger,
)
from shvatka.core.interfaces.dal.game import (
    GameByIdGetter,
    GameFileDeleter,
    GameFileRenamer,
    GameFileUploader,
    GameUpserter,
)
from shvatka.core.interfaces.dal.game_play import GamePlayerDao
from shvatka.core.interfaces.dal.organizer import OrgAdder
from shvatka.core.interfaces.dal.player import PlayerPromoter, TeamLeaver
from shvatka.core.interfaces.scheduler import Scheduler
from shvatka.core.interfaces.superusers import SuperusersResolver
from shvatka.core.levels.interactors import CreateLevelInteractor, EditLevelInteractor
from shvatka.core.notifications.adapters import (
    NotificationWriter,
    RequestNotifier,
    RequestStorage,
)
from shvatka.core.notifications.events import ActionResolvedInteractor
from shvatka.core.notifications.interactors import (
    DisableExpiredPushSubscriptionsInteractor,
    IssueNotificationsInteractor,
    ListNotificationsInteractor,
    MarkAllNotificationsReadInteractor,
    MarkNotificationsReadInteractor,
    UnreadCountInteractor,
)
from shvatka.core.notifications.request_interactors import (
    AcceptRequestInteractor,
    CancelRequestInteractor,
    CreateOrgInviteInteractor,
    CreatePlayerMergeRequestInteractor,
    CreatePromotionInviteInteractor,
    CreateTeamJoinInviteInteractor,
    CreateTeamJoinRequestInteractor,
    CreateTeamMergeRequestInteractor,
    DeclineRequestInteractor,
    ListRequestsInteractor,
)
from shvatka.core.players.admin_interactors import (
    AdminChangePlayerTgInteractor,
    AdminGetPlayerInteractor,
    AdminGetPlayerWaiverPointsInteractor,
    AdminMergePlayersInteractor,
    AdminSearchPlayersInteractor,
    AdminSetPlayerEmailInteractor,
    AdminSetPlayerUsernameInteractor,
)
from shvatka.core.players.interactors import (
    GetPlayerInteractor,
    GetPlayerStatInteractor,
    SearchPlayersInteractor,
)
from shvatka.core.players.interfaces import (
    AdminEmailSetter,
    AdminPlayerMerger,
    AdminPlayerReader,
    AdminPlayerWaiverPointsReader,
    AdminTgChanger,
    AdminUsernameSetter,
    PlayerMerger,
)
from shvatka.core.scenario.interactors import (
    AllGameKeysPrintInteractor,
    AllGameKeysReaderInteractor,
    GameScenarioTransitionsInteractor,
)
from shvatka.core.search.adapters import GlobalSearchDao
from shvatka.core.search.interactors import GlobalSearchInteractor
from shvatka.core.season.interactors import (
    AddSlotInteractor,
    EditSlotNoteInteractor,
    FindSlotsNearGameStartInteractor,
    GetCurrentSeasonInteractor,
    GetDefaultSlotDatesInteractor,
    GetSeasonInteractor,
    LinkGameToSlotInteractor,
    ListSeasonsInteractor,
    MoveSlotInteractor,
    PublishSeasonDigestInteractor,
    PublishSeasonInteractor,
    ReleaseSlotInteractor,
    RemoveSlotInteractor,
    SetSlotOrgsInteractor,
    TakeSlotInteractor,
    UnlinkGameFromSlotInteractor,
)
from shvatka.core.season.services import LinkedSlotSync, ScheduleChangeLog
from shvatka.core.services.current_game import CurrentGameProviderImpl
from shvatka.core.services.key import KeyProcessor, TimerProcessor
from shvatka.core.services.one_time_link import (
    GenerateOneTimeLoginLinkForPlayerInteractor,
    GenerateOneTimeLoginLinkInteractor,
)
from shvatka.core.teams.adapters import (
    AdminTeamMerger,
    CaptainedTeamsReader,
    CaptainTeamJoiner,
    ChatlessTeamCreator,
    TeamCaptainSetter,
)
from shvatka.core.teams.admin_interactors import (
    AdminAddPlayerToTeamInteractor,
    AdminChangeTeamCaptainInteractor,
    AdminMergeTeamsInteractor,
    AdminRemovePlayerFromTeamInteractor,
)
from shvatka.core.teams.interactors import (
    AddPlayerToTeamInteractor,
    ChangeCaptainInteractor,
    CreateTeamInteractor,
    EditTeamInteractor,
    GetTeamInteractor,
    JoinCaptainedTeamInteractor,
    MyCaptainedTeamsInteractor,
    RemovePlayerFromTeamInteractor,
    TeamPlayedGamesInteractor,
    TeamPlayersInteractor,
    TeamsListInteractor,
    UpdateTeamPlayerInteractor,
)
from shvatka.core.views.game import GameLogWriter, OrgNotifier
from shvatka.core.views.team import TeamNotifier
from shvatka.core.waiver.adapters import (
    AdminGameWaiversReader,
    AdminPollReader,
    AdminWaiverEditor,
    PollDraftsReader,
    PollVoteRemover,
    WaiverVoteAdder,
    WaiverVoteGetter,
)
from shvatka.core.waiver.admin_interactors import (
    AdminAddWaiverInteractor,
    AdminGameWaiversReaderInteractor,
    AdminPollReaderInteractor,
    AdminRemovePollVoteInteractor,
    AdminRemoveWaiverInteractor,
)
from shvatka.core.waiver.interactors import (
    AddWaiverVoteInteractor,
    AllWaiversDraftReaderInteractor,
    ReplaceTeamWaiversInteractor,
    TeamWaiversDraftReaderInteractor,
    WaiverCompleteReaderInteractor,
)
from shvatka.infrastructure.db.dao.complex.file import (
    FileGarbageCollectorImpl,
    GameFileDeleterImpl,
)
from shvatka.infrastructure.db.dao.complex.game import (
    AdminGameScenarioEditorImpl,
    AdminGameStatusChangerImpl,
    GameFileRenamerImpl,
    GameFilesGetterImpl,
    GameFileUploaderImpl,
    GamePlayDaoImpl,
    GameReleaseEditorImpl,
    GameReleaseReaderImpl,
    GameScenarioEditorImpl,
)
from shvatka.infrastructure.db.dao.complex.key_log import GameKeysReaderImpl
from shvatka.infrastructure.db.dao.complex.level_times import GameStatReaderImpl
from shvatka.infrastructure.db.dao.complex.player import (
    AdminEmailSetterImpl,
    AdminPlayerMergerImpl,
    AdminPlayerReaderImpl,
    AdminPlayerWaiverPointsReaderImpl,
    AdminTgChangerImpl,
    AdminUsernameSetterImpl,
)
from shvatka.infrastructure.db.dao.complex.search import GlobalSearchDaoImpl
from shvatka.infrastructure.db.dao.complex.team import (
    AdminTeamMergerImpl,
    CaptainedTeamsReaderImpl,
    CaptainTeamJoinerImpl,
    TeamCaptainSetterImpl,
)
from shvatka.infrastructure.db.dao.complex.waiver import (
    AdminGameWaiversReaderImpl,
    AdminPollReaderImpl,
    AdminWaiverEditorImpl,
    PollDraftsReaderImpl,
    PollVoteRemoverImpl,
    WaiverVoteAdderImpl,
    WaiverVoteGetterImpl,
)
from shvatka.infrastructure.db.dao.holder import HolderDao
from shvatka.infrastructure.superusers import ConfigSuperusersResolver
from shvatka.tgbot.config.models.bot import BotConfig
from shvatka.tgbot.services.action_requests import ActionResolvedInteractorImpl
from shvatka.tgbot.views.action_request import BotRequestNotifier


class ContextProvider(Provider):
    scope = Scope.REQUEST
    current_game = provide(CurrentGameProviderImpl, provides=CurrentGameProvider)
    action_resolved = provide(ActionResolvedInteractorImpl, provides=ActionResolvedInteractor)

    @provide
    def request_notifier(
        self, bot: Bot, dao: HolderDao, requests: RequestStorage, bot_config: BotConfig
    ) -> RequestNotifier:
        return BotRequestNotifier(
            bot=bot,
            requests=requests,
            player_dao=dao.player,
            team_dao=dao.team,
            team_players_dao=dao.team_player,
            game_log_chat=bot_config.game_log_chat,
        )

    @provide
    def superusers_resolver(self, config: Config, dao: HolderDao) -> SuperusersResolver:
        return ConfigSuperusersResolver(config=config, player_dao=dao.player)


class GamePlayProvider(Provider):
    scope = Scope.REQUEST

    game_keys_reader_dao = provide(GameKeysReaderImpl, provides=GameKeysReader)
    get_game_keys_interactor = provide(GameKeysReaderInteractor)

    game_stat_reader_dao = provide(GameStatReaderImpl, provides=GameStatReader)
    get_game_state_interactor = provide(GameStatReaderInteractor)
    get_game_results_file_interactor = provide(GameResultsFileInteractor)

    game_files_reader_dao = provide(GameFilesGetterImpl, provides=GameFileReader)
    file_reader = provide(GameFileReaderInteractor)
    game_play_reader_interactor = provide(GamePlayReaderInteractor)
    passed_levels_reader_interactor = provide(PassedLevelsReaderInteractor)

    @provide
    def game_play_dao(self, dao: HolderDao, current_game: CurrentGameProvider) -> GamePlayDao:
        # `cache` is per-request scratch space, not a dependency dishka can build
        return GamePlayDaoImpl(dao=dao, current_game=current_game, cache={})

    game_play_role_reader = provide(GamePlayRoleReader)

    check_key_interactor = provide(CheckKeyInteractor)
    key_processor = provide(KeyProcessor)
    timer_event_interactor = provide(GamePlayTimerInteractor)
    timer_processor = provide(TimerProcessor)

    @provide
    def game_by_id_getter(self, dao: HolderDao) -> GameByIdGetter:
        return dao.game

    all_game_keys_reader_interactor = provide(AllGameKeysReaderInteractor)
    all_game_keys_print_interactor = provide(AllGameKeysPrintInteractor)
    transitions_reader_interactor = provide(GameScenarioTransitionsInteractor)


class GameEditProvider(Provider):
    scope = Scope.REQUEST

    my_games = provide(MyGamesInteractor)

    @provide
    def my_game(self, dao: HolderDao) -> MyGameInteractor:
        return MyGameInteractor(dao.game)

    create_game = provide(CreateGameInteractor)
    create_level = provide(CreateLevelInteractor)
    edit_level = provide(EditLevelInteractor)

    @provide
    def game_name_editor(self, dao: HolderDao) -> GameNameEditor:
        return dao.game

    rename_game = provide(RenameGameInteractor)
    game_wide_reader = provide(GameWideReaderInteractor)
    edit_game_wide = provide(EditGameWideInteractor)

    get_draft = provide(GetGameDraftInteractor)
    save_draft = provide(SaveGameDraftInteractor)
    discard_draft = provide(DiscardGameDraftInteractor)

    game_scenario_editor = provide(GameScenarioEditorImpl, provides=GameScenarioEditor)

    @provide
    def change_scenario(
        self, dao: GameScenarioEditor, retort: Retort
    ) -> ChangeGameScenarioInteractor:
        return ChangeGameScenarioInteractor(dao=dao, retort=retort)

    @provide
    def import_zip(
        self, dao: GameUpserter, retort: Retort, file_gateway: FileGateway
    ) -> ImportGameZipInteractor:
        return ImportGameZipInteractor(dao=dao, retort=retort, file_gateway=file_gateway)

    @provide
    def export_zip(
        self, dao: GamePackager, retort: Retort, file_gateway: FileGateway
    ) -> ExportGameZipInteractor:
        return ExportGameZipInteractor(dao=dao, retort=retort, file_gateway=file_gateway)

    @provide
    def change_start_at(
        self,
        dao: HolderDao,
        scheduler: Scheduler,
        game_log: GameLogWriter,
        slot_sync: LinkedSlotSync,
    ) -> PlanGameStartInteractor:
        return PlanGameStartInteractor(
            getter=dao.game,
            dao=dao.game,
            scheduler=scheduler,
            game_log=game_log,
            slot_sync=slot_sync,
        )

    @provide
    def game_status_changer(self, dao: HolderDao) -> GameStatusChanger:
        return dao.game

    change_status = provide(ChangeGameStatusInteractor)

    game_file_uploader = provide(GameFileUploaderImpl, provides=GameFileUploader)

    @provide
    def upload_file(
        self, dao: GameFileUploader, storage: FileStorage, file_gateway: FileGateway
    ) -> UploadGameFileInteractor:
        return UploadGameFileInteractor(storage=storage, dao=dao, file_gateway=file_gateway)

    game_file_renamer = provide(GameFileRenamerImpl, provides=GameFileRenamer)

    @provide
    def rename_file(self, dao: GameFileRenamer) -> RenameGameFileInteractor:
        return RenameGameFileInteractor(dao=dao)

    game_file_deleter = provide(GameFileDeleterImpl, provides=GameFileDeleter)

    @provide
    def delete_file(self, dao: GameFileDeleter, storage: FileStorage) -> DeleteGameFileInteractor:
        return DeleteGameFileInteractor(dao=dao, storage=storage)

    @provide
    def list_orgs(self, dao: HolderDao) -> ListGameOrgsInteractor:
        return ListGameOrgsInteractor(game_dao=dao.game, org_dao=dao.organizer)

    @provide
    def add_org(self, dao: HolderDao, org_adder: OrgAdder) -> AddGameOrgInteractor:
        return AddGameOrgInteractor(
            game_dao=dao.game,
            player_dao=dao.player,
            org_getter=dao.organizer,
            org_adder=org_adder,
            org_deleted_flipper=dao.organizer,
        )

    @provide
    def change_org_permission(self, dao: HolderDao) -> ChangeOrgPermissionInteractor:
        return ChangeOrgPermissionInteractor(game_dao=dao.game, org_dao=dao.organizer)

    @provide
    def remove_org(self, dao: HolderDao) -> RemoveGameOrgInteractor:
        return RemoveGameOrgInteractor(game_dao=dao.game, org_dao=dao.organizer)


class GameReleaseProvider(Provider):
    scope = Scope.REQUEST

    game_release_reader = provide(GameReleaseReaderImpl, provides=GameReleaseReader)
    game_release_editor = provide(GameReleaseEditorImpl, provides=GameReleaseEditor)

    get_release = provide(GetGameReleaseInteractor)
    save_release = provide(SaveGameReleaseInteractor)
    delete_release = provide(DeleteGameReleaseInteractor)
    save_release_post = provide(SaveReleasePostInteractor)
    clear_release_post = provide(ClearReleasePostInteractor)


class WaiverProvider(Provider):
    scope = Scope.REQUEST

    waivers_reader_interactor = provide(TeamWaiversDraftReaderInteractor)
    add_waiver_vote = provide(AddWaiverVoteInteractor)
    waivers_complete_reader_interactor = provide(WaiverCompleteReaderInteractor)
    waiver_draft_reader_interactor = provide(AllWaiversDraftReaderInteractor)
    replace_team_waivers_interactor = provide(ReplaceTeamWaiversInteractor)

    waiver_vote_adder_dao = provide(WaiverVoteAdderImpl, provides=WaiverVoteAdder)
    waiver_vote_getter_dao = provide(WaiverVoteGetterImpl, provides=WaiverVoteGetter)
    poll_drafts_reader_dao = provide(PollDraftsReaderImpl, provides=PollDraftsReader)


class PlayerProvider(Provider):
    scope = Scope.REQUEST

    @provide
    def get_player(self, dao: HolderDao) -> GetPlayerInteractor:
        return GetPlayerInteractor(player_dao=dao.player, team_player_dao=dao.team_player)

    @provide
    def search_players(self, dao: HolderDao) -> SearchPlayersInteractor:
        return SearchPlayersInteractor(dao=dao.player)

    @provide
    def get_player_stat(self, dao: HolderDao) -> GetPlayerStatInteractor:
        return GetPlayerStatInteractor(
            player_dao=dao.player,
            history_dao=dao.team_player,
            played_games_dao=dao.player,
        )

    @provide
    def get_otl_link_interactor(
        self, dao: HolderDao, url_factory: UrlFactory
    ) -> GenerateOneTimeLoginLinkInteractor:
        return GenerateOneTimeLoginLinkInteractor(
            token_creator=dao.one_time_token,
            url_factory=url_factory,
        )


class TeamProvider(Provider):
    scope = Scope.REQUEST

    @provide
    def get_teams(self, dao: HolderDao) -> TeamsListInteractor:
        return TeamsListInteractor(dao=dao.team)

    @provide
    def get_team(self, dao: HolderDao) -> GetTeamInteractor:
        return GetTeamInteractor(dao=dao.team)

    @provide
    def get_team_stat(self, dao: HolderDao) -> TeamPlayedGamesInteractor:
        return TeamPlayedGamesInteractor(team_dao=dao.team, played_games_dao=dao.team)

    @provide
    def get_team_players(self, dao: HolderDao) -> TeamPlayersInteractor:
        return TeamPlayersInteractor(
            team_dao=dao.team, players_dao=dao.team_player, counter=dao.player
        )

    @provide
    def add_player(self, dao: HolderDao, notifier: TeamNotifier) -> AddPlayerToTeamInteractor:
        return AddPlayerToTeamInteractor(
            dao=dao.team_player, team_dao=dao.team, player_dao=dao.player, notifier=notifier
        )

    @provide
    def remove_player(
        self, dao: HolderDao, team_leaver: TeamLeaver, notifier: TeamNotifier
    ) -> RemovePlayerFromTeamInteractor:
        return RemovePlayerFromTeamInteractor(
            dao=team_leaver, player_dao=dao.player, notifier=notifier
        )

    @provide
    def update_team_player(self, dao: HolderDao) -> UpdateTeamPlayerInteractor:
        return UpdateTeamPlayerInteractor(
            dao=dao.team_player, team_dao=dao.team, player_dao=dao.player
        )

    @provide
    def edit_team(self, dao: HolderDao, notifier: TeamNotifier) -> EditTeamInteractor:
        return EditTeamInteractor(dao=dao.team, team_player_dao=dao.team_player, notifier=notifier)

    captained_teams_reader = provide(CaptainedTeamsReaderImpl, provides=CaptainedTeamsReader)

    my_captained_teams = provide(MyCaptainedTeamsInteractor)

    captain_team_joiner = provide(CaptainTeamJoinerImpl, provides=CaptainTeamJoiner)

    join_captained_team = provide(JoinCaptainedTeamInteractor)

    team_captain_setter = provide(TeamCaptainSetterImpl, provides=TeamCaptainSetter)

    change_captain = provide(ChangeCaptainInteractor)

    @provide
    def create_team(
        self, dao: ChatlessTeamCreator, game_log: GameLogWriter
    ) -> CreateTeamInteractor:
        return CreateTeamInteractor(dao=dao, game_log=game_log)


class SearchProvider(Provider):
    scope = Scope.REQUEST

    global_search_dao = provide(GlobalSearchDaoImpl, provides=GlobalSearchDao)

    global_search = provide(GlobalSearchInteractor)


class AdminProvider(Provider):
    scope = Scope.REQUEST

    # DAO adapters
    admin_poll_reader_dao = provide(AdminPollReaderImpl, provides=AdminPollReader)
    poll_vote_remover_dao = provide(PollVoteRemoverImpl, provides=PollVoteRemover)
    admin_waivers_reader_dao = provide(AdminGameWaiversReaderImpl, provides=AdminGameWaiversReader)
    admin_waiver_editor_dao = provide(AdminWaiverEditorImpl, provides=AdminWaiverEditor)

    admin_email_setter = provide(AdminEmailSetterImpl, provides=AdminEmailSetter)
    admin_tg_changer = provide(AdminTgChangerImpl, provides=AdminTgChanger)
    admin_username_setter = provide(AdminUsernameSetterImpl, provides=AdminUsernameSetter)
    admin_player_reader = provide(AdminPlayerReaderImpl, provides=AdminPlayerReader)
    admin_player_merger_dao = provide(AdminPlayerMergerImpl, provides=AdminPlayerMerger)
    admin_player_waiver_points_dao = provide(
        AdminPlayerWaiverPointsReaderImpl, provides=AdminPlayerWaiverPointsReader
    )
    admin_team_merger_dao = provide(AdminTeamMergerImpl, provides=AdminTeamMerger)

    # Interactors
    admin_set_email = provide(AdminSetPlayerEmailInteractor)
    admin_change_tg = provide(AdminChangePlayerTgInteractor)
    admin_set_username = provide(AdminSetPlayerUsernameInteractor)
    admin_get_player = provide(AdminGetPlayerInteractor)
    admin_poll_reader = provide(AdminPollReaderInteractor)
    admin_remove_poll_vote = provide(AdminRemovePollVoteInteractor)
    admin_merge_players = provide(AdminMergePlayersInteractor)
    admin_player_waiver_points = provide(AdminGetPlayerWaiverPointsInteractor)
    admin_merge_teams = provide(AdminMergeTeamsInteractor)
    admin_change_team_captain = provide(AdminChangeTeamCaptainInteractor)

    @provide
    def admin_add_player_to_team(
        self, dao: HolderDao, notifier: TeamNotifier
    ) -> AdminAddPlayerToTeamInteractor:
        return AdminAddPlayerToTeamInteractor(
            dao=dao.team_player, team_dao=dao.team, player_dao=dao.player, notifier=notifier
        )

    @provide
    def admin_remove_player_from_team(
        self, dao: HolderDao, team_leaver: TeamLeaver, notifier: TeamNotifier
    ) -> AdminRemovePlayerFromTeamInteractor:
        return AdminRemovePlayerFromTeamInteractor(
            dao=team_leaver, player_dao=dao.player, notifier=notifier
        )

    admin_waivers_reader = provide(AdminGameWaiversReaderInteractor)
    admin_add_waiver = provide(AdminAddWaiverInteractor)
    admin_remove_waiver = provide(AdminRemoveWaiverInteractor)

    @provide
    def admin_search_players(self, dao: HolderDao) -> AdminSearchPlayersInteractor:
        return AdminSearchPlayersInteractor(dao=dao.player)

    admin_update_scenario = provide(AdminUpdateGameScenarioInteractor)
    admin_game_wide_reader = provide(AdminGameWideReaderInteractor)
    admin_upload_file = provide(AdminUploadGameFileInteractor)

    file_garbage_collector_dao = provide(
        FileGarbageCollectorImpl, provides=FileGarbageCollectorDao
    )

    @provide
    def collect_file_garbage(
        self, dao: FileGarbageCollectorDao, storage: FileStorage
    ) -> CollectFileGarbageInteractor:
        return CollectFileGarbageInteractor(dao=dao, storage=storage)

    admin_game_scenario_editor = provide(
        AdminGameScenarioEditorImpl, provides=AdminGameScenarioEditor
    )
    admin_game_status_changer = provide(
        AdminGameStatusChangerImpl, provides=AdminGameStatusChanger
    )

    @provide
    def admin_level_resender(self, dao: GamePlayerDao) -> AdminLevelResender:
        # the play dao already answers both questions; the admin sees only these two
        return dao

    admin_games_list = provide(AdminGamesListInteractor)
    admin_change_game_status = provide(AdminChangeGameStatusInteractor)
    admin_resend_current_level = provide(AdminResendCurrentLevelInteractor)

    @provide
    def admin_otl(
        self, dao: HolderDao, url_factory: UrlFactory
    ) -> GenerateOneTimeLoginLinkForPlayerInteractor:
        return GenerateOneTimeLoginLinkForPlayerInteractor(
            player_getter=dao.player,
            token_creator=dao.one_time_token,
            url_factory=url_factory,
        )


class NotificationProvider(Provider):
    scope = Scope.REQUEST

    list_notifications = provide(ListNotificationsInteractor)
    unread_count = provide(UnreadCountInteractor)
    mark_read = provide(MarkNotificationsReadInteractor)
    mark_all_read = provide(MarkAllNotificationsReadInteractor)
    issue_notifications = provide(IssueNotificationsInteractor)
    disable_expired_push = provide(DisableExpiredPushSubscriptionsInteractor)


class SeasonProvider(Provider):
    scope = Scope.REQUEST

    change_log = provide(ScheduleChangeLog)
    slot_sync = provide(LinkedSlotSync)

    default_slot_dates = provide(GetDefaultSlotDatesInteractor)
    get_season = provide(GetSeasonInteractor)
    get_current_season = provide(GetCurrentSeasonInteractor)
    list_seasons = provide(ListSeasonsInteractor)
    publish_season = provide(PublishSeasonInteractor)
    add_slot = provide(AddSlotInteractor)
    move_slot = provide(MoveSlotInteractor)
    edit_slot_note = provide(EditSlotNoteInteractor)
    remove_slot = provide(RemoveSlotInteractor)
    take_slot = provide(TakeSlotInteractor)
    release_slot = provide(ReleaseSlotInteractor)
    set_slot_orgs = provide(SetSlotOrgsInteractor)
    find_slots_near = provide(FindSlotsNearGameStartInteractor)
    link_game = provide(LinkGameToSlotInteractor)
    unlink_game = provide(UnlinkGameFromSlotInteractor)
    publish_digest = provide(PublishSeasonDigestInteractor)


class RequestProvider(Provider):
    scope = Scope.REQUEST

    @provide
    def create_team_join_invite(
        self,
        dao: HolderDao,
        requests: RequestStorage,
        notifications: NotificationWriter,
        notifier: RequestNotifier,
    ) -> CreateTeamJoinInviteInteractor:
        return CreateTeamJoinInviteInteractor(
            requests=requests,
            notifications=notifications,
            team_dao=dao.team,
            player_dao=dao.player,
            team_player_dao=dao.team_player,
            notifier=notifier,
        )

    @provide
    def create_team_join_request(
        self,
        dao: HolderDao,
        requests: RequestStorage,
        notifications: NotificationWriter,
        notifier: RequestNotifier,
    ) -> CreateTeamJoinRequestInteractor:
        return CreateTeamJoinRequestInteractor(
            requests=requests,
            notifications=notifications,
            team_dao=dao.team,
            team_players_dao=dao.team_player,
            notifier=notifier,
        )

    @provide
    def create_org_invite(
        self,
        dao: HolderDao,
        requests: RequestStorage,
        notifications: NotificationWriter,
        org_adder: OrgAdder,
        notifier: RequestNotifier,
    ) -> CreateOrgInviteInteractor:
        return CreateOrgInviteInteractor(
            requests=requests,
            notifications=notifications,
            player_dao=dao.player,
            org_adder=org_adder,
            notifier=notifier,
        )

    @provide
    def create_promotion_invite(
        self,
        dao: HolderDao,
        requests: RequestStorage,
        notifications: NotificationWriter,
        notifier: RequestNotifier,
    ) -> CreatePromotionInviteInteractor:
        return CreatePromotionInviteInteractor(
            requests=requests,
            notifications=notifications,
            player_dao=dao.player,
            notifier=notifier,
        )

    @provide
    def create_team_merge_request(
        self,
        dao: HolderDao,
        requests: RequestStorage,
        notifications: NotificationWriter,
        superusers: SuperusersResolver,
        notifier: RequestNotifier,
    ) -> CreateTeamMergeRequestInteractor:
        return CreateTeamMergeRequestInteractor(
            requests=requests,
            notifications=notifications,
            team_dao=dao.team,
            superusers=superusers,
            notifier=notifier,
        )

    @provide
    def create_player_merge_request(
        self,
        dao: HolderDao,
        requests: RequestStorage,
        notifications: NotificationWriter,
        superusers: SuperusersResolver,
        notifier: RequestNotifier,
    ) -> CreatePlayerMergeRequestInteractor:
        return CreatePlayerMergeRequestInteractor(
            requests=requests,
            notifications=notifications,
            player_dao=dao.player,
            superusers=superusers,
            notifier=notifier,
        )

    @provide
    def accept_request(
        self,
        dao: HolderDao,
        requests: RequestStorage,
        notifications: NotificationWriter,
        org_adder: OrgAdder,
        team_merger: TeamMerger,
        player_merger: PlayerMerger,
        player_promoter: PlayerPromoter,
        team_notifier: TeamNotifier,
        org_notifier: OrgNotifier,
        game_log: GameLogWriter,
        bus: Bus,
    ) -> AcceptRequestInteractor:
        return AcceptRequestInteractor(
            requests=requests,
            notifications=notifications,
            team_joiner=dao.team_player,
            team_dao=dao.team,
            team_player_dao=dao.team_player,
            player_dao=dao.player,
            org_adder=org_adder,
            team_merger=team_merger,
            player_merger=player_merger,
            player_promoter=player_promoter,
            game_log=game_log,
            team_notifier=team_notifier,
            org_notifier=org_notifier,
            bus=bus,
        )

    @provide
    def decline_request(
        self, dao: HolderDao, requests: RequestStorage, notifications: NotificationWriter, bus: Bus
    ) -> DeclineRequestInteractor:
        return DeclineRequestInteractor(
            requests=requests,
            notifications=notifications,
            team_dao=dao.team,
            team_player_dao=dao.team_player,
            bus=bus,
        )

    @provide
    def cancel_request(self, requests: RequestStorage, bus: Bus) -> CancelRequestInteractor:
        return CancelRequestInteractor(requests=requests, bus=bus)

    @provide
    def list_requests(self, requests: RequestStorage) -> ListRequestsInteractor:
        return ListRequestsInteractor(requests=requests)
