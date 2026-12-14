from typing import Any

from adaptix import Retort
from aiogram_dialog import DialogManager
from dishka import FromDishka
from dishka.integrations.aiogram_dialog import inject

from shvatka.core.interfaces.identity import IdentityProvider
from shvatka.core.models.dto import action
from shvatka.core.services.game import get_full_game
from shvatka.core.services.level import get_all_my_free_levels
from shvatka.infrastructure.db.dao.holder import HolderDao


async def get_game_name(dialog_manager: DialogManager, **_):
    data = dialog_manager.dialog_data
    return {
        "game_name": data["game_name"],
    }


@inject
async def select_my_levels(
    dialog_manager: DialogManager,
    dao: FromDishka[HolderDao],
    identity: FromDishka[IdentityProvider],
    **_,
):
    author = await identity.get_required_player()
    levels = await get_all_my_free_levels(author, dao.level)
    return {
        "levels": levels,
    }


@inject
async def select_full_game(
    dialog_manager: DialogManager,
    dao: FromDishka[HolderDao],
    identity: FromDishka[IdentityProvider],
    **_,
):
    data: dict[str, Any] = dialog_manager.start_data  # type: ignore[assignment]
    id_: int = data["game_id"]
    game = await get_full_game(id_, identity, dao.game)
    return {
        "levels": game.levels,
        "game": game,
    }


@inject
async def get_game_wide_conditions(dialog_manager: DialogManager, retort: FromDishka[Retort], **_):
    data = dialog_manager.dialog_data
    conditions = retort.load(data["conditions"], list[action.GameKeyEffectsCondition])
    return {"conditions": list(enumerate(conditions))}
