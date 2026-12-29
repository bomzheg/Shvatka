from collections.abc import Sequence

from shvatka.core.models.dto import action, hints
from shvatka.tgbot.views.keys import render_keys


def render_effects_key_caption(
    effect_key: action.KeyEffectsCondition,
) -> tuple[str, Sequence[hints.AnyHint]]:
    text = f"Ключ:\n{render_keys(effect_key.keys)}\n"
    effect_caption, hints_ = render_effects_caption(effect_key.effects)
    return text + effect_caption, hints_


def render_effects_timer_caption(
    effect_timer: action.LevelTimerEffectsCondition,
) -> tuple[str, Sequence[hints.AnyHint]]:
    text = f"Таймер срабатывает в {effect_timer.action_time} мин.\n"
    effect_caption, hints_ = render_effects_caption(effect_timer.effects)
    return text + effect_caption, hints_


def render_route(level_up: bool, next_level: Sequence[str] | None) -> str:
    levels = ", ".join(next_level or ())
    if not level_up:
        return f"открывает {levels}, текущий уровень остаётся" if levels else ""
    if next_level is None:
        return "переход на следующий уровень"
    if not next_level:
        return "переход к финишу"
    return f"переход на {'уровни' if len(next_level) > 1 else 'уровень'} {levels}"


def render_effects_caption(effects: action.Effects) -> tuple[str, Sequence[hints.AnyHint]]:
    text = ""
    if effects.is_no_effects():
        return "Не имеет эффектов", []
    if effects.moves_team():
        text += f"{render_route(effects.level_up, effects.next_level)}\n"
    if bonus := effects.bonus_minutes:
        if bonus > 0:
            text += f"Приносит бонус {bonus} мин.\n"
        else:
            text += f"Накладывает штраф {abs(bonus)} мин.\n"
    if effects.hints_:
        text += "Даёт бонусные подсказки:"
    return text, effects.hints_
