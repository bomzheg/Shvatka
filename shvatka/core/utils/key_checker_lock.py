from typing import Protocol

from shvatka.core.models import dto


class KeyCheckerLock(Protocol):
    async def acquire(self):
        raise NotImplementedError

    async def release(self):
        raise NotImplementedError

    async def __aenter__(self) -> None:
        await self.acquire()

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.release()


class KeyCheckerFactory(Protocol):
    """Serializes level testing, which lives in memory and has no transaction.

    The game itself is serialized by the database: see
    :meth:`GamePlayerDao.lock_team_progress`.
    """

    def lock_player(self, player: dto.Player) -> KeyCheckerLock:
        raise NotImplementedError
