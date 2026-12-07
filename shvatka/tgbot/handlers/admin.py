from functools import partial

from aiogram import Router, types
from aiogram.filters import Command, CommandObject
from dishka import FromDishka
from dishka.integrations.aiogram import inject

from shvatka.core.interfaces.dal.complex import TeamMerger
from shvatka.core.notifications.request_interactors import CreatePlayerMergeRequestInteractor
from shvatka.core.services.team import get_team_by_id, merge_teams
from shvatka.core.views.game import GameLogWriter
from shvatka.infrastructure.db.dao.holder import HolderDao
from shvatka.tgbot.filters import is_superuser
from shvatka.tgbot.services.identity import TgBotIdentityProvider
from shvatka.tgbot.views.commands import MERGE_PLAYERS, MERGE_TEAMS


@inject
async def merge_teams_command(
    message: types.Message,
    command: CommandObject,
    game_log: FromDishka[GameLogWriter],
    dao: FromDishka[HolderDao],
    team_merger: FromDishka[TeamMerger],
):
    if not command.args:
        await message.reply(
            "После команды следует указать аргументы. "
            "Сначала id команды в новом движке, а потом id команды с форума."
        )
        return
    old_id, new_id = map(int, command.args.split())
    primary = await get_team_by_id(new_id, dao.team)
    assert primary.captain
    secondary = await get_team_by_id(old_id, dao.team)
    log_event = await merge_teams(primary.captain, primary, secondary, team_merger)
    await team_merger.commit()
    await game_log.log(log_event)
    await message.reply(f"Успешно объединены {primary.name} и {secondary.name}")


@inject
async def merge_players_command(
    message: types.Message,
    command: CommandObject,
    identity: FromDishka[TgBotIdentityProvider],
    interactor: FromDishka[CreatePlayerMergeRequestInteractor],
):
    if not command.args:
        await message.reply(
            "После команды следует указать аргументы. "
            "Сначала id игрока в новом движке, а потом id игрока с форума."
        )
        return
    # help above: first the id in the new engine (kept, primary), then the forum id
    new_id, old_id = map(int, command.args.split())
    await interactor(identity=identity, primary_player_id=new_id, secondary_player_id=old_id)
    await message.reply("Заявка на объединение отправлена")


def setup(superusers: list[int]) -> Router:
    router = Router(name=__name__)
    is_superuser_ = partial(is_superuser, superusers=superusers)
    router.message.filter(is_superuser_)

    router.message.register(merge_teams_command, Command(MERGE_TEAMS))
    router.message.register(merge_players_command, Command(MERGE_PLAYERS))

    return router
