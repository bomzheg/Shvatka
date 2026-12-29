from adaptix import Retort
from aiogram_dialog import DialogManager
from dishka import FromDishka
from dishka.integrations.aiogram_dialog import inject

from shvatka.core.models.dto import hints
from shvatka.tgbot.views.level import render_route


@inject
async def get_effects(dialog_manager: DialogManager, retort: FromDishka[Retort], **kwargs):
    hints_: list[hints.AnyHint] = retort.load(
        dialog_manager.dialog_data["hints"], list[hints.AnyHint]
    )
    bonus: float = dialog_manager.dialog_data["bonus_minutes"]
    level_up: bool = dialog_manager.dialog_data["level_up"]
    next_level: list[str] | None = dialog_manager.dialog_data["next_level"]
    return {
        "bonus_minutes": bonus,
        "level_up": level_up,
        "next_level": next_level,
        "route": render_route(level_up, next_level),
        "hints": hints_,
        "level_id": dialog_manager.dialog_data.get("level_id", None),
        "game_id": dialog_manager.dialog_data.get("game_id", None),
        "with_navigation": dialog_manager.dialog_data.get("with_navigation", True),
    }


@inject
async def get_hints(dialog_manager: DialogManager, retort: FromDishka[Retort], **_):
    dialog_data = dialog_manager.dialog_data

    hints_ = retort.load(dialog_data["hints"], list[hints.AnyHint])
    return {
        "hints": hints_,
        "numerated_hints": list(enumerate(hints_)),
    }
