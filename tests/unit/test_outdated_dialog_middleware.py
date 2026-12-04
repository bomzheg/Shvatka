from datetime import datetime
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from aiogram import Dispatcher, Router
from aiogram.dispatcher.event.bases import UNHANDLED
from aiogram.types import CallbackQuery, Chat, ErrorEvent, Message, Update
from aiogram_dialog import DialogManager, StartMode, setup_dialogs
from aiogram_dialog.api.exceptions import UnknownState
from aiogram_dialog.manager.manager_middleware import MANAGER_KEY, ManagerMiddleware

from shvatka.common.docs import DocsUrlFactory
from shvatka.core.utils.datetime_utils import tz_utc
from shvatka.tgbot import states
from shvatka.tgbot.dialogs import setup_outdated_dialogs
from shvatka.tgbot.dialogs.outdated import (
    UNKNOWN_STATE,
    DialogOutdated,
    OutdatedDialogMiddleware,
    restart_unknown_state,
)
from shvatka.tgbot.handlers import errors
from tests.fixtures.user_constants import create_tg_user

NOTIFY = "Ты больше не состоишь в команде"


def create_callback() -> CallbackQuery:
    return CallbackQuery(
        id="1",
        data="whatever",
        chat_instance="--",
        from_user=create_tg_user(),
    )


def create_message() -> Message:
    return Message(
        message_id=1,
        date=datetime.fromtimestamp(1234567890, tz=tz_utc),
        chat=Chat(id=1, type="private"),
        from_user=create_tg_user(),
        text="whatever",
    )


def create_manager() -> DialogManager:
    return AsyncMock(DialogManager)


def assert_main_menu_restarted(manager: DialogManager) -> None:
    manager.start.assert_awaited_once_with(  # type: ignore[attr-defined]
        states.MainMenuSG.main, mode=StartMode.RESET_STACK
    )


async def run(event: Any, manager: DialogManager | None) -> None:
    async def handler(_event: Any, _data: dict[str, Any]) -> None:
        raise DialogOutdated(NOTIFY, "player 1 is not in a team anymore")

    data: dict[str, Any] = {} if manager is None else {MANAGER_KEY: manager}
    await OutdatedDialogMiddleware()(handler, event, data)


@pytest.mark.asyncio
async def test_button_click_is_answered_with_alert_and_menu_restarted():
    manager = create_manager()

    with patch.object(CallbackQuery, "answer", new_callable=AsyncMock) as answer:
        await run(create_callback(), manager)

    answer.assert_awaited_once_with(NOTIFY, show_alert=True)
    assert_main_menu_restarted(manager)


@pytest.mark.asyncio
async def test_typed_answer_is_replied_and_menu_restarted():
    manager = create_manager()

    with patch.object(Message, "answer", new_callable=AsyncMock) as answer:
        await run(create_message(), manager)

    answer.assert_awaited_once_with(NOTIFY)
    assert_main_menu_restarted(manager)


@pytest.mark.asyncio
async def test_dialogs_under_the_broken_one_are_dropped_too():
    manager = create_manager()

    with patch.object(CallbackQuery, "answer", new_callable=AsyncMock):
        await run(create_callback(), manager)

    manager.done.assert_not_awaited()
    assert_main_menu_restarted(manager)


@pytest.mark.asyncio
async def test_user_is_still_notified_without_a_dialog_manager():
    with patch.object(CallbackQuery, "answer", new_callable=AsyncMock) as answer:
        await run(create_callback(), None)

    answer.assert_awaited_once_with(NOTIFY, show_alert=True)


@pytest.mark.parametrize("observer", ["callback_query", "message"])
def test_installed_inside_the_aiogram_dialog_manager(observer: str):
    router = Router()
    setup_dialogs(router)
    setup_outdated_dialogs(router)

    middlewares = list(router.observers[observer].middleware)
    assert isinstance(middlewares[-1], OutdatedDialogMiddleware)
    assert any(isinstance(m, ManagerMiddleware) for m in middlewares[:-1])


@pytest.mark.asyncio
async def test_other_errors_are_not_swallowed():
    async def handler(_event: Any, _data: dict[str, Any]) -> None:
        raise ValueError("something else")

    with pytest.raises(ValueError, match="something else"):
        await OutdatedDialogMiddleware()(handler, create_callback(), {})


def unknown_state_error(**update: Any) -> ErrorEvent:
    return ErrorEvent(
        update=Update(update_id=1, **update),
        exception=UnknownState("Unknown state group RemovedSG"),
    )


@pytest.mark.asyncio
async def test_unknown_state_on_click_is_alerted_and_stack_reset():
    manager = create_manager()

    with patch.object(CallbackQuery, "answer", new_callable=AsyncMock) as answer:
        await restart_unknown_state(unknown_state_error(callback_query=create_callback()), manager)

    answer.assert_awaited_once_with(UNKNOWN_STATE, show_alert=True)
    assert_main_menu_restarted(manager)


@pytest.mark.asyncio
async def test_unknown_state_on_message_is_replied_and_stack_reset():
    manager = create_manager()

    with patch.object(Message, "answer", new_callable=AsyncMock) as answer:
        await restart_unknown_state(unknown_state_error(message=create_message()), manager)

    answer.assert_awaited_once_with(UNKNOWN_STATE)
    assert_main_menu_restarted(manager)


def test_unknown_state_is_handled_by_the_dialogs_router():
    router = Router()
    setup_dialogs(router)
    setup_outdated_dialogs(router)

    assert any(h.callback is restart_unknown_state for h in router.errors.handlers)


@pytest.mark.asyncio
async def test_unknown_state_passes_root_error_handlers():
    # only the dialogs router's errors observer has a dialog manager to reset the stack with
    dp = Dispatcher()
    errors.setup(dp, log_chat_id=0, docs=AsyncMock(DocsUrlFactory))

    event = unknown_state_error(callback_query=create_callback())
    result = await dp.errors.trigger(event, bot=AsyncMock())

    assert result is UNHANDLED
