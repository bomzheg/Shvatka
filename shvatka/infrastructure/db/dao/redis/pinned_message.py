import logging
from collections.abc import Iterable
from datetime import timedelta

from redis.asyncio.client import Redis

logger = logging.getLogger(__name__)


class PinnedMessageDao:
    TTL = timedelta(days=30)

    def __init__(self, redis: Redis, prefix: str = "pinned") -> None:
        self.redis = redis
        self.prefix = prefix

    async def save(
        self,
        chat_id: int,
        category: str,
        message_ids: Iterable[int],
        level_number: int | None = None,
    ) -> None:
        suffix = "" if level_number is None else f":{level_number}"
        ids = [f"{message_id}{suffix}" for message_id in message_ids]
        if not ids:
            return
        key = self._create_key(chat_id=chat_id, category=category)
        await self.redis.rpush(key, *ids)
        await self.redis.expire(key, self.TTL)

    async def pop_all(self, chat_id: int, category: str) -> list[int]:
        key = self._create_key(chat_id=chat_id, category=category)
        message_ids = await self.redis.lrange(key, 0, -1)
        await self.redis.delete(key)
        return [int(message_id.split(b":")[0]) for message_id in message_ids]

    async def pop_level(self, chat_id: int, category: str, level_number: int) -> list[int]:
        key = self._create_key(chat_id=chat_id, category=category)
        suffix = f":{level_number}".encode()
        message_ids = [
            message_id
            for message_id in await self.redis.lrange(key, 0, -1)
            if message_id.endswith(suffix)
        ]
        for message_id in message_ids:
            await self.redis.lrem(key, 1, message_id)
        return [int(message_id.removesuffix(suffix)) for message_id in message_ids]

    def _create_key(self, chat_id: int, category: str) -> str:
        return f"{self.prefix}:{category}:{chat_id}"
