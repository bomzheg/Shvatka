from aiogram import F
from aiogram_dialog import Dialog, Window
from aiogram_dialog.widgets.input import MessageInput, TextInput
from aiogram_dialog.widgets.kbd import (
    Button,
    Cancel,
    ListGroup,
    SwitchTo,
)
from aiogram_dialog.widgets.text import Case, Const, Jinja

from shvatka.tgbot import states
from shvatka.tgbot.dialogs.paging import SmartScrollingGroup
from shvatka.tgbot.dialogs.preview_data import PREVIEW_EFFECTS_DATA, PREVIEW_HINTS_DATA

from .getters import get_effects, get_hints
from .handlers import (
    check_level_id,
    delete_single_hint,
    effects_on_start,
    not_correct_id,
    process_hint,
    process_level_up_change,
    process_routed_level_id,
    save_effects,
    save_new_bonus,
    show_single_hint,
    wrong_bonus_value,
)

effects = Dialog(
    Window(
        Jinja(
            "<pre>{{dialog_data['effect_id']}}</pre>\n"
            "Эффекты:\n"
            "{% if hints %}"
            "💡Подсказки: {{hints | hints}}\n"
            "{% endif %}"
            "{% if bonus_minutes %}"
            "{% if bonus_minutes > 0 %}"
            "💰Бонус"
            "{% elif bonus_minutes < 0 %}"
            "💸Штраф"
            "{% endif %}: {{bonus_minutes}} минут\n"
            "{% endif %}"
            "{% if level_up %}"
            "{% if next_level %}"
            "🔀Переход на уровень {{next_level}}"
            "{% else %}"
            "🚩Переход на следующий уровень"
            "{% endif %}"
            "{% endif %}"
        ),
        SwitchTo(
            Jinja("💡Подсказки"),
            id="to_hints",
            state=states.EffectsSG.hints,
        ),
        SwitchTo(
            Jinja("💰Бонус"),
            id="to_bonus",
            state=states.EffectsSG.bonus,
        ),
        Button(
            Jinja("🚩Завершение уровня"),
            id="level_up",
            on_click=process_level_up_change,
            when=F["with_navigation"],
        ),
        SwitchTo(
            Jinja("🔀Переход на уровень"),
            id="to_routed",
            state=states.EffectsSG.routed_level_up,
            when=F["level_up"] & F["game_id"] & F["with_navigation"],
        ),
        Button(
            Jinja("✅Сохранить"),
            id="done",
            on_click=save_effects,
        ),
        Cancel(Const("🔙Назад")),
        state=states.EffectsSG.menu,
        getter=get_effects,
        preview_data=PREVIEW_EFFECTS_DATA,
    ),
    Window(
        Jinja(
            "💰Бонус\n"
            "Текущий размер бонуса этого эффекта: {{bonus_minutes}} мин.\n"
            "Если нужно изменить - пришли новое значение бонуса (+бонус, -штраф)\n"
            "Введи 0, если хочешь чтобы бонуса не было"
        ),
        TextInput(
            id="bonus_input",
            type_factory=float,
            on_success=save_new_bonus,
            on_error=wrong_bonus_value,
        ),
        SwitchTo(
            Jinja("🔙К меню эффектов"),
            id="to_menu",
            state=states.EffectsSG.menu,
        ),
        state=states.EffectsSG.bonus,
        getter=get_effects,
        preview_data=PREVIEW_EFFECTS_DATA,
    ),
    Window(
        Jinja("🔀Переход на уровень:\n{{next_level}}"),
        TextInput(
            type_factory=check_level_id,
            on_error=not_correct_id,
            on_success=process_routed_level_id,
            id="level_id",
        ),
        SwitchTo(
            Jinja("🔙К меню эффектов"),
            id="to_menu",
            state=states.EffectsSG.menu,
        ),
        state=states.EffectsSG.routed_level_up,
        getter=get_effects,
        preview_data=PREVIEW_EFFECTS_DATA,
    ),
    Window(
        Jinja("💡Подсказки\n\n{{hints | hints}}"),
        SmartScrollingGroup(
            ListGroup(
                Button(
                    Jinja("{{item[1] | single_hint}}"),
                    on_click=show_single_hint,
                    id="show",
                ),
                Button(
                    Const("🗑"),
                    on_click=delete_single_hint,
                    id="delete",
                ),
                id="hints",
                item_id_getter=lambda x: x[0],
                items="numerated_hints",
            ),
            id="hints_sg",
            width=2,
            height=10,
        ),
        SwitchTo(Const("📝Добавить"), state=states.EffectsSG.add_hints, id="to_add_part"),
        SwitchTo(
            Jinja("🔙К меню эффектов"),
            id="to_menu",
            state=states.EffectsSG.menu,
        ),
        getter=get_hints,
        state=states.EffectsSG.hints,
        preview_data=PREVIEW_HINTS_DATA,
    ),
    Window(
        Jinja("Подсказка выходящая в {{time}} мин."),
        Case(
            {
                False: Const("Присылай сообщения с подсказками (текст, фото, видео итд)"),
                True: Jinja("{{hints | hints}}\n" "Можно прислать ещё сообщения или вернуться"),
            },
            selector=F["hints"].len() > 0,
        ),
        MessageInput(func=process_hint),
        SwitchTo(
            text=Const("Вернуться"),
            state=states.EffectsSG.hints,
            id="to_details",
        ),
        getter=get_hints,
        state=states.EffectsSG.add_hints,
        preview_data=PREVIEW_HINTS_DATA,
    ),
    on_start=effects_on_start,
)
