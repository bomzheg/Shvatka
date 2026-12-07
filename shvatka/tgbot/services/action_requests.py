from dataclasses import dataclass

from aiogram import Bot

from shvatka.core.interfaces.bus import ActionRequestResolved
from shvatka.core.notifications.adapters import RequestStorage
from shvatka.core.notifications.events import ActionResolvedInteractor
from shvatka.tgbot.views.utils import total_remove_msg


@dataclass
class ActionResolvedInteractorImpl(ActionResolvedInteractor):
    bot: Bot
    requests: RequestStorage

    async def __call__(self, event: ActionRequestResolved) -> None:
        bot_messages = await self.requests.get_bot_messages(event.request_id)
        for message in bot_messages:
            await total_remove_msg(
                self.bot,
                chat_id=message.chat_id,
                msg_id=message.message_id,
            )
