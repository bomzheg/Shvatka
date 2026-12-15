from aiogram import F
from aiogram.types import ContentType
from aiogram_dialog import Dialog, Window
from aiogram_dialog.widgets.input import MessageInput
from aiogram_dialog.widgets.kbd import (
    Button,
    Cancel,
    ListGroup,
    Multiselect,
    Next,
    Select,
    SwitchTo,
)
from aiogram_dialog.widgets.text import Const, Format, Jinja

from shvatka.tgbot import states
from shvatka.tgbot.dialogs.paging import SmartScrollingGroup
from shvatka.tgbot.dialogs.preview_data import (
    PREVIEW_EFFECTS_CONDITIONS,
    PREVIEW_FULL_GAME,
    PREVIEW_GAME,
    PREVIEW_LEVELS,
    PreviewStart,
)

from .getters import (
    get_game_name,
    get_game_wide_conditions,
    select_full_game,
    select_my_levels,
)
from .handlers import (
    add_level_handler,
    delete_game_wide_key,
    edit_game_wide_key,
    edit_level,
    on_start_game_wide_keys,
    process_game_wide_key_result,
    process_name,
    process_zip_scn,
    save_game,
    save_game_wide_keys,
    start_add_game_wide_key,
    start_game_wide_keys,
)

game_writer = Dialog(
    Window(
        Const(
            "<b>Выбираем название игры</b>\n\n"
            "Для этого дай ей название."
            "Название игры будет видно всем схватчикам во время игры "
            "и в последующих статистиках, поэтому выбирай мудро!"
            "\n"
            "Внимание! ID и название файла не должны содержать "
            "конфиденциальной информации, дающих представление о "
            "ключах, локациях и другой существенной информации "
            "поскольку ID и название файла попадают в лог-файлы, предназначенные "
            "для чтения системным администратором"
        ),
        MessageInput(func=process_name),
        SwitchTo(Const("Загрузить из zip"), id="game_from_zip", state=states.GameWriteSG.from_zip),
        Cancel(Const("🔙Отменить")),
        state=states.GameWriteSG.game_name,
        preview_add_transitions=[Next()],
    ),
    Window(
        Jinja("Игра <b>{{game_name}}</b>\n\n"),
        Const("<b>Уровни</b>\n\nВыбери уровни которые нужно добавить"),
        SmartScrollingGroup(
            Multiselect(
                Format("✓ {item.name_id} #{item.db_id}"),
                Format("{item.name_id} #{item.db_id}"),
                id="my_free_level_ids",
                item_id_getter=lambda x: x.db_id,
                items="levels",
            ),
            id="my_free_levels_sg",
            width=1,
            height=10,
        ),
        Button(
            Const("Сохранить"),
            id="save_levels",
            on_click=save_game,
        ),
        Cancel(Const("🔙Не создавать игру")),
        state=states.GameWriteSG.levels,
        getter=[get_game_name, select_my_levels],
        preview_data={"game_name": PREVIEW_GAME.name, "levels": PREVIEW_LEVELS},
    ),
    Window(
        Const("Жду zip-файл с готовой игрой"),
        Cancel(Const("🔙Отменить")),
        MessageInput(func=process_zip_scn, content_types=ContentType.DOCUMENT),
        state=states.GameWriteSG.from_zip,
    ),
)


game_editor = Dialog(
    Window(
        Jinja("Игра <b>{{game.name}}</b> содержит {{ levels | length }} уровней.\n\n"),
        Const("<b>Уровни игры</b>"),
        SwitchTo(
            Const("📑Добавить уровень"),
            id="to_add_level",
            state=states.GameEditSG.add_level,
        ),
        SmartScrollingGroup(
            Select(
                Format("{item.name_id}"),
                id="game_level_ids",
                item_id_getter=lambda x: x.db_id,
                items="levels",
                on_click=edit_level,
            ),
            id="game_levels_sg",
            width=1,
            height=10,
        ),
        Button(
            Const("🌐Бонусные ключи игры"),
            id="to_game_wide_keys",
            on_click=start_game_wide_keys,
        ),
        Cancel(Const("🔙Назад")),
        state=states.GameEditSG.current_levels,
        getter=select_full_game,
        preview_data={"game": PREVIEW_FULL_GAME, "levels": PREVIEW_LEVELS},
        preview_add_transitions=[
            PreviewStart(states.LevelManageSG.menu),
            PreviewStart(states.GameWideKeysSG.menu),
        ],
    ),
    Window(
        Jinja("Игра <b>{{game.name}}</b>\n\n"),
        Const("<b>Уровни</b>\n\nВыбери уровни которые нужно добавить"),
        SmartScrollingGroup(
            Select(
                Format("{item.name_id} #{item.db_id}"),
                id="level_select",
                item_id_getter=lambda x: x.db_id,
                items="levels",
                on_click=add_level_handler,
            ),
            id="my_free_levels_sg",
            width=1,
            height=10,
        ),
        SwitchTo(Const("🔙Назад"), id="back", state=states.GameEditSG.current_levels),
        state=states.GameEditSG.add_level,
        getter=(select_full_game, select_my_levels),
        preview_data={"game": PREVIEW_FULL_GAME, "levels": PREVIEW_LEVELS},
    ),
)


game_wide_keys_dialog = Dialog(
    Window(
        Const(
            "🌐<b>Бонусные ключи игры</b>\n\n"
            "Работают на любом уровне, но каждый засчитывается команде один раз за игру. "
            "Дают только бонус и подсказки: на другой уровень не переводят.\n\n"
        ),
        Jinja(
            "{% for index, c in conditions %}"
            "{{index + 1}}: {{c.effects | effects}}\n"
            "{% for key in c.keys %}"
            "  🔑<code>{{key}}</code>\n"
            "{% endfor %}\n"
            "{% endfor %}",
            when=F["conditions"],
        ),
        Const("Пока нет ни одного", when=~F["conditions"]),
        SmartScrollingGroup(
            ListGroup(
                Button(
                    Jinja("{{item[0] + 1}} - {{item[1].effects | effects}}"),
                    id="edit_game_wide_key",
                    on_click=edit_game_wide_key,
                ),
                Button(Const("🗑"), id="delete_game_wide_key", on_click=delete_game_wide_key),
                id="game_wide_keys",
                item_id_getter=lambda x: x[0],
                items="conditions",
            ),
            id="game_wide_keys_sg",
            width=2,
            height=10,
        ),
        Button(Const("➕Добавить"), id="add_game_wide_key", on_click=start_add_game_wide_key),
        Button(Const("✅Сохранить"), id="save_game_wide_keys", on_click=save_game_wide_keys),
        Cancel(Const("🔙Назад")),
        state=states.GameWideKeysSG.menu,
        getter=get_game_wide_conditions,
        preview_data={"conditions": PREVIEW_EFFECTS_CONDITIONS},
        preview_add_transitions=[PreviewStart(states.KeyEffectsSG.menu)],
    ),
    on_start=on_start_game_wide_keys,
    on_process_result=process_game_wide_key_result,
)
