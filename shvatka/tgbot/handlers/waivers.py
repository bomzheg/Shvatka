from contextlib import suppress

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, or_f
from aiogram.types import CallbackQuery, LinkPreviewOptions, Message
from aiogram.utils.markdown import html_decoration as hd
from dishka import FromDishka
from dishka.integrations.aiogram import inject

from shvatka.core.interfaces.current_game import CurrentGameProvider
from shvatka.core.interfaces.dal.waiver import WaiverApprover
from shvatka.core.models import dto
from shvatka.core.models.enums import GameStatus
from shvatka.core.models.enums.played import Played
from shvatka.core.players.player import get_full_team_player, get_my_team
from shvatka.core.utils import exceptions
from shvatka.core.utils.exceptions import AnotherGameIsActive, PlayerNotInTeam
from shvatka.core.waiver.adapters import WaiverVoteAdder
from shvatka.core.waiver.interactors import (
    AddWaiverVoteInteractor,
    TeamWaiversDraftReaderInteractor,
)
from shvatka.core.waiver.services import (
    approve_waivers,
    check_allow_approve_waivers,
    force_add_vote,
    get_not_played_team_players,
    revoke_vote_by_captain,
)
from shvatka.infrastructure.db.dao.holder import HolderDao
from shvatka.tgbot import keyboards as kb
from shvatka.tgbot.filters.game_status import GameStatusFilter
from shvatka.tgbot.filters.is_team import IsTeamFilter
from shvatka.tgbot.filters.team_player import TeamPlayerFilter
from shvatka.tgbot.services.identity import TgBotIdentityProvider
from shvatka.tgbot.services.waiver import get_saved_message, swap_saved_message
from shvatka.tgbot.utils.router import disable_router_on_game
from shvatka.tgbot.views.commands import APPROVE_WAIVERS_COMMAND, START_WAIVERS_COMMAND
from shvatka.tgbot.views.utils import total_remove_msg
from shvatka.tgbot.views.waiver import (
    get_waiver_final_text,
    get_waiver_poll_text,
    start_approve_waivers,
)


@inject
async def start_waivers(
    message: Message,
    dao: FromDishka[HolderDao],
    bot: Bot,
    identity_provider: FromDishka[TgBotIdentityProvider],
    current_game: FromDishka[CurrentGameProvider],
    interactor: FromDishka[TeamWaiversDraftReaderInteractor],
):
    game = await current_game.get_required_game()
    try:
        waiver_results = await interactor(game_id=game.id, identity=identity_provider)
        check_allow_approve_waivers(await identity_provider.get_required_full_team_player())
    except (exceptions.PermissionsError, exceptions.PlayerNotInTeam):
        with suppress(TelegramAPIError):
            await message.delete()
            return
        await message.reply("Управлять вейверами может только капитан!")
        return
    team = await identity_provider.get_team()
    assert team is not None
    chat_id = team.get_required_chat_id()
    msg = await bot.send_message(
        chat_id=chat_id,
        text=get_waiver_poll_text(waiver_results, game),
        reply_markup=kb.get_kb_waivers(team, game),
        link_preview_options=LinkPreviewOptions(is_disabled=True),
    )
    old_msg_id = await swap_saved_message(game, msg, dao.poll)
    await total_remove_msg(bot, chat_id, old_msg_id)


@inject
async def add_vote_handler(
    c: CallbackQuery,
    callback_data: kb.WaiverVoteCD,
    current_game: FromDishka[CurrentGameProvider],
    add_interactor: FromDishka[AddWaiverVoteInteractor],
    identity_provider: FromDishka[TgBotIdentityProvider],
    read_interactor: FromDishka[TeamWaiversDraftReaderInteractor],
):
    team = await identity_provider.get_team()
    if not team or team.id != callback_data.team_id:
        raise PlayerNotInTeam(team=team)
    game = await current_game.get_required_game()
    await add_interactor(
        identity=identity_provider,
        vote=callback_data.vote,
    )
    waiver_results = await read_interactor(game_id=game.id, identity=identity_provider)
    await c.message.edit_text(  # type: ignore[union-attr]
        text=get_waiver_poll_text(waiver_results, game),
        reply_markup=kb.get_kb_waivers(team, game),
        link_preview_options=LinkPreviewOptions(is_disabled=True),
    )


@inject
async def start_approve_waivers_cmd_handler(
    _: Message,
    dao: FromDishka[HolderDao],
    bot: Bot,
    identity_provider: FromDishka[TgBotIdentityProvider],
    read_interactor: FromDishka[TeamWaiversDraftReaderInteractor],
    current_game: FromDishka[CurrentGameProvider],
):
    game = await current_game.get_required_game()
    player = await identity_provider.get_required_player()
    user = await identity_provider.get_required_user()
    team = await get_my_team(player, dao.team_player)
    check_allow_approve_waivers(await identity_provider.get_required_full_team_player())
    assert team is not None
    await total_remove_msg(
        bot=bot,
        chat_id=team.get_required_chat_id(),
        msg_id=await get_saved_message(game, team, dao.poll),
    )
    waiver_results = await read_interactor(game_id=game.id, identity=identity_provider)
    await bot.send_message(
        chat_id=user.tg_id,
        **start_approve_waivers(game, team, waiver_results),
    )


@inject
async def start_approve_waivers_cb_handler(
    c: CallbackQuery,
    callback_data: kb.WaiverToApproveCD,
    dao: FromDishka[HolderDao],
    bot: Bot,
    identity_provider: FromDishka[TgBotIdentityProvider],
    read_interactor: FromDishka[TeamWaiversDraftReaderInteractor],
    current_game: FromDishka[CurrentGameProvider],
):
    game = await current_game.get_required_game()
    player = await identity_provider.get_required_player()
    user = await identity_provider.get_required_user()
    check_same_game(callback_data, game, player)
    team = await get_my_team(player, dao.team_player)
    check_same_team(callback_data, player, team)
    assert team
    check_allow_approve_waivers(await identity_provider.get_required_full_team_player())
    await c.answer("Бот написал в ЛС")
    await total_remove_msg(
        bot=bot,
        chat_id=team.get_required_chat_id(),
        msg_id=await get_saved_message(game, team, dao.poll),
    )
    waiver_results = await read_interactor(game_id=game.id, identity=identity_provider)
    await bot.send_message(
        chat_id=user.tg_id,
        **start_approve_waivers(game, team, waiver_results),
    )


@inject
async def waiver_main_menu(
    c: CallbackQuery,
    callback_data: kb.WaiverMainCD,
    dao: FromDishka[HolderDao],
    identity_provider: FromDishka[TgBotIdentityProvider],
    read_interactor: FromDishka[TeamWaiversDraftReaderInteractor],
    current_game: FromDishka[CurrentGameProvider],
):
    game = await current_game.get_required_game()
    player = await identity_provider.get_required_player()
    check_same_game(callback_data, game, player)
    team = await get_my_team(player, dao.team_player)
    if team is None:
        raise PlayerNotInTeam(player=player, team=team)
    check_same_team(callback_data, player, team)
    check_allow_approve_waivers(await identity_provider.get_required_full_team_player())
    waiver_results = await read_interactor(game_id=game.id, identity=identity_provider)
    await c.message.edit_text(  # type: ignore[union-attr]
        **start_approve_waivers(game, team, waiver_results)
    )


@inject
async def confirm_approve_waivers_handler(
    c: CallbackQuery,
    callback_data: kb.WaiverConfirmCD,
    dao: FromDishka[HolderDao],
    bot: Bot,
    identity_provider: FromDishka[TgBotIdentityProvider],
    interactor: FromDishka[TeamWaiversDraftReaderInteractor],
    current_game: FromDishka[CurrentGameProvider],
    waiver_approver: FromDishka[WaiverApprover],
):
    game = await current_game.get_required_game()
    player = await identity_provider.get_required_player()
    check_same_game(callback_data, game, player)
    team = await get_my_team(player, dao.team_player)
    check_same_team(callback_data, player, team)
    assert team
    chat_id = team.get_required_chat_id()
    await approve_waivers(game=game, team=team, approver=player, dao=waiver_approver)
    waiver_results = await interactor(game_id=game.id, identity=identity_provider)
    await bot.send_message(
        chat_id=chat_id,
        text=get_waiver_final_text(waiver_results, game),
        link_preview_options=LinkPreviewOptions(is_disabled=True),
    )
    await c.answer("Вейверы успешно опубликованы!")
    assert c.message
    await total_remove_msg(bot, chat_id=c.message.chat.id, msg_id=c.message.message_id)


@inject
async def cancel_waivers_handler(
    c: CallbackQuery,
    callback_data: kb.WaiverConfirmCD,
    dao: FromDishka[HolderDao],
    bot: Bot,
    identity_provider: FromDishka[TgBotIdentityProvider],
    current_game: FromDishka[CurrentGameProvider],
):
    game = await current_game.get_required_game()
    player = await identity_provider.get_required_player()
    check_same_game(callback_data, game, player)
    team = await get_my_team(player, dao.team_player)
    check_same_team(callback_data, player, team)
    assert team
    await c.answer("Сбор вейверов в вашей команде отменён!", show_alert=True)
    assert c.message
    await total_remove_msg(bot, chat_id=c.message.chat.id, msg_id=c.message.message_id)


@inject
async def waiver_user_menu(
    c: CallbackQuery,
    callback_data: kb.WaiverManagePlayerCD,
    dao: FromDishka[HolderDao],
    identity_provider: FromDishka[TgBotIdentityProvider],
    current_game: FromDishka[CurrentGameProvider],
):
    game = await current_game.get_required_game()
    player = await identity_provider.get_required_player()
    check_same_game(callback_data, game, player)
    team = await get_my_team(player, dao.team_player)
    check_same_team(callback_data, player, team)
    assert team

    subject_player = await dao.player.get_by_id(callback_data.player_id)
    await c.message.edit_text(  # type: ignore[union-attr]
        text=f"Схватчик {hd.quote(subject_player.name_mention)} команды {hd.quote(team.name)} "
        f"заявил что хочет участвовать в игре {hd.quote(game.name)}. Что хотите с ним делать?",
        reply_markup=kb.get_kb_waiver_one_player(team=team, player=subject_player, game=game),
        link_preview_options=LinkPreviewOptions(is_disabled=True),
    )


@inject
async def waiver_remove_user_vote(
    c: CallbackQuery,
    callback_data: kb.WaiverRemovePlayerCD,
    dao: FromDishka[HolderDao],
    identity_provider: FromDishka[TgBotIdentityProvider],
    read_interactor: FromDishka[TeamWaiversDraftReaderInteractor],
    current_game: FromDishka[CurrentGameProvider],
    waiver_approver: FromDishka[WaiverApprover],
):
    game = await current_game.get_required_game()
    player = await identity_provider.get_required_player()
    check_same_game(callback_data, game, player)
    team = await get_my_team(player, dao.team_player)
    if team is None:
        raise PlayerNotInTeam(player=player, team=team)
    check_same_team(callback_data, player, team)
    target = await dao.player.get_by_id(callback_data.player_id)
    await revoke_vote_by_captain(game, team, player, target, waiver_approver)
    waiver_results = await read_interactor(game_id=game.id, identity=identity_provider)
    await c.message.edit_text(  # type: ignore[union-attr]
        **start_approve_waivers(game, team, waiver_results)
    )


@inject
async def waiver_add_force_menu(
    c: CallbackQuery,
    callback_data: kb.WaiverRemovePlayerCD,
    dao: FromDishka[HolderDao],
    identity_provider: FromDishka[TgBotIdentityProvider],
    current_game: FromDishka[CurrentGameProvider],
    waiver_approver: FromDishka[WaiverApprover],
):
    game = await current_game.get_required_game()
    player = await identity_provider.get_required_player()
    check_same_game(callback_data, game, player)
    team = await get_my_team(player, dao.team_player)
    if team is None:
        raise PlayerNotInTeam(player=player, team=team)
    check_same_team(callback_data, player, team)
    check_allow_approve_waivers(await get_full_team_player(player, team, waiver_approver))
    players = await get_not_played_team_players(team=team, dao=waiver_approver)
    await c.message.edit_text(  # type: ignore[union-attr]
        text="Кого из игроков добавить в список вейверов принудительно?",
        reply_markup=kb.get_kb_force_add_waivers(team, players, game),
        link_preview_options=LinkPreviewOptions(is_disabled=True),
    )


@inject
async def add_force_player(
    c: CallbackQuery,
    callback_data: kb.WaiverAddPlayerForceCD,
    dao: FromDishka[HolderDao],
    identity_provider: FromDishka[TgBotIdentityProvider],
    waiver_vote_adder_dao: FromDishka[WaiverVoteAdder],
    current_game: FromDishka[CurrentGameProvider],
    waiver_approver: FromDishka[WaiverApprover],
):
    game = await current_game.get_required_game()
    player = await identity_provider.get_required_player()
    check_same_game(callback_data, game, player)
    team = await get_my_team(player, dao.team_player)
    if team is None:
        raise PlayerNotInTeam(player=player, team=team)
    check_same_team(callback_data, player, team)
    check_allow_approve_waivers(await get_full_team_player(player, team, waiver_approver))
    target = await dao.player.get_by_id(callback_data.player_id)
    await force_add_vote(game, team, target, Played.yes, dao=waiver_vote_adder_dao)
    players = await get_not_played_team_players(team=team, dao=waiver_approver)
    await c.message.edit_text(  # type: ignore[union-attr]
        text="Кого из игроков добавить в список вейверов принудительно?",
        reply_markup=kb.get_kb_force_add_waivers(team, players, game),
        link_preview_options=LinkPreviewOptions(is_disabled=True),
    )


async def player_is_not_captain(c: CallbackQuery):
    await c.answer("Недостаточно прав", show_alert=True, cache_time=10)


async def player_not_in_team_handler(c: CallbackQuery):
    await c.answer("Вы не состоите в этой команде", show_alert=True, cache_time=10)


def check_same_team(
    callback_data: kb.IWaiverCD, player: dto.Player, team: dto.Team | None
) -> None:
    if team is None or team.id != callback_data.team_id:
        raise PlayerNotInTeam(
            player=player,
            team=team,
            notify_user="Ты не состоишь в команде, за которую подаёшь вейверы!",
        )


def check_same_game(callback_data: kb.IWaiverCD, game: dto.Game, player: dto.Player) -> None:
    if game.id != callback_data.game_id:
        raise AnotherGameIsActive(game=game, player=player)


def setup() -> Router:
    router = Router(name=__name__)
    disable_router_on_game(router)

    captain_router = router.include_router(Router(name=__name__ + ".captain"))
    player_router = router.include_router(Router(name=__name__ + ".player"))
    fallback_router = router.include_router(Router(name=__name__ + ".fallback"))

    router.message.filter(
        GameStatusFilter(status=GameStatus.getting_waivers),
    )
    router.callback_query.filter(
        GameStatusFilter(status=GameStatus.getting_waivers),
    )
    player_router.callback_query.filter(TeamPlayerFilter())
    captain_router.callback_query.filter(TeamPlayerFilter(can_manage_waivers=True))

    captain_router.message.register(
        start_waivers,
        Command(START_WAIVERS_COMMAND),
        or_f(IsTeamFilter(), F.chat.type == ChatType.PRIVATE),
    )
    player_router.callback_query.register(
        add_vote_handler,
        kb.WaiverVoteCD.filter(),
        IsTeamFilter(),
    )
    captain_router.message.register(
        start_approve_waivers_cmd_handler,
        Command(APPROVE_WAIVERS_COMMAND),
    )
    captain_router.callback_query.register(
        start_approve_waivers_cb_handler,
        kb.WaiverToApproveCD.filter(),
    )
    player_router.callback_query.register(
        player_is_not_captain,
        kb.WaiverToApproveCD.filter(),
    )
    fallback_router.callback_query.register(
        player_is_not_captain,
        kb.WaiverToApproveCD.filter(),
    )
    captain_router.callback_query.register(
        confirm_approve_waivers_handler,
        kb.WaiverConfirmCD.filter(),
    )
    player_router.callback_query.register(
        player_is_not_captain,
        kb.WaiverConfirmCD.filter(),
    )
    fallback_router.callback_query.register(
        player_is_not_captain,
        kb.WaiverConfirmCD.filter(),
    )

    captain_router.callback_query.register(
        cancel_waivers_handler,
        kb.WaiverCancelCD.filter(),
    )
    player_router.callback_query.register(
        player_is_not_captain,
        kb.WaiverCancelCD.filter(),
    )
    fallback_router.callback_query.register(
        player_is_not_captain,
        kb.WaiverCancelCD.filter(),
    )

    captain_router.callback_query.register(
        waiver_user_menu,
        kb.WaiverManagePlayerCD.filter(),
    )
    captain_router.callback_query.register(
        waiver_main_menu,
        kb.WaiverMainCD.filter(),
    )
    captain_router.callback_query.register(
        waiver_remove_user_vote,
        kb.WaiverRemovePlayerCD.filter(),
    )
    captain_router.callback_query.register(
        waiver_add_force_menu,
        kb.WaiverAddForceMenuCD.filter(),
    )
    captain_router.callback_query.register(
        add_force_player,
        kb.WaiverAddPlayerForceCD.filter(),
    )
    fallback_router.callback_query.register(
        player_not_in_team_handler,
        kb.WaiverVoteCD.filter(),
    )
    # TODO добавить обработку событий ниже, сработавших не в тот статус
    return router
