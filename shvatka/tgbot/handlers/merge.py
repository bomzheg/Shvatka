from functools import partial

from aiogram import Bot, Router
from aiogram.types import CallbackQuery, Message
from aiogram_dialog.api.protocols import BgManagerFactory
from dishka import FromDishka
from dishka.integrations.aiogram import inject

from shvatka.core.interfaces.dal.complex import TeamMerger
from shvatka.core.players.interfaces import PlayerMerger
from shvatka.core.players.player import merge_players
from shvatka.core.services.team import get_team_by_id, merge_teams
from shvatka.core.views.game import GameLogWriter
from shvatka.infrastructure.db.dao.holder import HolderDao
from shvatka.tgbot import keyboards as kb
from shvatka.tgbot.filters import is_superuser
from shvatka.tgbot.utils.router import disable_router_on_game


async def confirm_merge_not_superuser(callback_query: CallbackQuery):
    await callback_query.answer("Недостаточно прав, сорян", cache_time=3600)


@inject
async def confirm_merge_team(
    callback_query: CallbackQuery,
    callback_data: kb.TeamMergeCD,
    dao: FromDishka[HolderDao],
    game_log: FromDishka[GameLogWriter],
    bg_manager_factory: FromDishka[BgManagerFactory],
    team_merger: FromDishka[TeamMerger],
    bot: Bot,
):
    primary = await get_team_by_id(callback_data.primary_team_id, dao.team)
    assert primary.captain
    secondary = await get_team_by_id(callback_data.secondary_team_id, dao.team)
    log_event = await merge_teams(primary.captain, primary, secondary, team_merger)
    await team_merger.commit()
    await game_log.log(log_event)
    await callback_query.answer("Успешно объединено")
    assert isinstance(callback_query.message, Message)
    await callback_query.message.edit_reply_markup(reply_markup=None)
    captain_chat_id: int = primary.captain.get_chat_id()  # type: ignore[assignment]
    bg = bg_manager_factory.bg(bot=bot, user_id=captain_chat_id, chat_id=captain_chat_id)
    await bg.update({})


@inject
async def confirm_merge_players(
    callback_query: CallbackQuery,
    callback_data: kb.PlayerMergeCD,
    dao: FromDishka[HolderDao],
    game_log: FromDishka[GameLogWriter],
    bg_manager_factory: FromDishka[BgManagerFactory],
    player_merger: FromDishka[PlayerMerger],
    bot: Bot,
):
    primary = await dao.player.get_identities_by_id(callback_data.primary_player_id)
    secondary = await dao.player.get_identities_by_id(callback_data.secondary_player_id)
    log_event = await merge_players(primary, secondary, player_merger)
    await player_merger.commit()
    await game_log.log(log_event)
    await callback_query.answer("Успешно объединено")
    assert isinstance(callback_query.message, Message)
    await callback_query.message.edit_reply_markup(reply_markup=None)
    primary_chat_id: int = primary.get_chat_id()  # type: ignore[assignment]
    bg = bg_manager_factory.bg(bot=bot, user_id=primary_chat_id, chat_id=primary_chat_id)
    await bg.update({})


def setup(superusers: list[int]) -> Router:
    router = Router(name=__name__)
    disable_router_on_game(router)
    is_superuser_ = partial(is_superuser, superusers=superusers)
    router.callback_query.register(confirm_merge_team, kb.TeamMergeCD.filter(), is_superuser_)
    router.callback_query.register(confirm_merge_not_superuser, kb.TeamMergeCD.filter())
    router.callback_query.register(confirm_merge_players, kb.PlayerMergeCD.filter(), is_superuser_)
    router.callback_query.register(confirm_merge_not_superuser, kb.PlayerMergeCD.filter())
    return router
