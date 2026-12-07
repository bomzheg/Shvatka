import asyncio

from shvatka.core.models import dto
from shvatka.core.utils.key_checker_lock import KeyCheckerFactory, KeyCheckerLock


class MemoryLock(KeyCheckerLock):
    def __init__(self) -> None:
        self.lock = asyncio.Lock()

    async def acquire(self):
        await self.lock.acquire()

    async def release(self):
        self.lock.release()


class MemoryLockFactory(KeyCheckerFactory):
    def __init__(self) -> None:
        self.player_locks: dict[int, MemoryLock] = {}

    def lock_player(self, player: dto.Player) -> KeyCheckerLock:
        return self.player_locks.setdefault(player.id, MemoryLock())
