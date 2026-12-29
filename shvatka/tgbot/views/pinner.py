import asyncio
import enum
import logging
import typing
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import timedelta

from aiogram import Bot
from aiogram.types import Message

from shvatka.infrastructure.db.dao import PinnedMessageDao
from shvatka.tgbot.services.bot_rights import BotRights

logger = logging.getLogger(__name__)


class PinCategory(enum.StrEnum):
    level = "level"
    """Level puzzle and its hints - unpinned when the team leaves the level."""
    bonus = "bonus"
    """Bonus hints (for a key or by a timer) - unpinned when the game is finished."""


@dataclass
class MessagePinner:
    bot: Bot
    dao: PinnedMessageDao
    rights: BotRights

    SLEEP: typing.ClassVar[timedelta] = timedelta(seconds=1)

    async def pin(
        self,
        chat_id: int,
        messages: Iterable[Message],
        category: PinCategory,
        caption: Message | None = None,
        level_number: int | None = None,
    ) -> None:
        if not await self.rights.can_pin(chat_id):
            logger.info("bot can't pin messages in chat %s", chat_id)
            return
        pinned: list[int] = [
            message.message_id
            for message in messages
            if await self._pin_one(chat_id=chat_id, message_id=message.message_id)
        ]
        if caption is not None and await self._pin_one(
            chat_id=chat_id, message_id=caption.message_id, notify=True
        ):
            pinned.append(caption.message_id)
        if not pinned:
            return
        try:
            await self.dao.save(
                chat_id=chat_id,
                category=category.value,
                message_ids=pinned,
                level_number=level_number,
            )
        except Exception as e:
            logger.exception(
                "can't save pinned messages %s of chat %s", pinned, chat_id, exc_info=e
            )

    async def unpin(
        self, chat_id: int, category: PinCategory, level_number: int | None = None
    ) -> None:
        """
        :param level_number: unpin only what was pinned for this level
        """
        if not await self.rights.can_pin(chat_id):
            # ids are kept, so messages can be unpinned when rights are back
            logger.info("bot can't unpin messages in chat %s", chat_id)
            return
        try:
            if level_number is None:
                message_ids = await self.dao.pop_all(chat_id=chat_id, category=category.value)
            else:
                message_ids = await self.dao.pop_level(
                    chat_id=chat_id, category=category.value, level_number=level_number
                )
        except Exception as e:
            logger.exception(
                "can't get pinned messages (%s) of chat %s", category.value, chat_id, exc_info=e
            )
            return
        for message_id in message_ids:
            await asyncio.sleep(self.SLEEP.total_seconds())
            await self._unpin_one(chat_id=chat_id, message_id=message_id)

    async def _pin_one(self, chat_id: int, message_id: int, notify: bool = False) -> bool:
        try:
            await self.bot.pin_chat_message(
                chat_id=chat_id,
                message_id=message_id,
                disable_notification=not notify,
            )
        except Exception as e:  # noqa: BLE001  # pinning is best-effort
            logger.warning("can't pin message %s in chat %s", message_id, chat_id, exc_info=e)
            return False
        return True

    async def _unpin_one(self, chat_id: int, message_id: int) -> None:
        try:
            await self.bot.unpin_chat_message(chat_id=chat_id, message_id=message_id)
        except Exception as e:  # noqa: BLE001  # unpinning is best-effort
            logger.warning("can't unpin message %s in chat %s", message_id, chat_id, exc_info=e)
