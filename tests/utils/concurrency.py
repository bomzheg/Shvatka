"""Two requests of the game at the same moment, each on a session of its own.

The first one is held right before its commit: whatever the second one reads
meanwhile is what a real second request would read while the first is still in
flight (issue #421).
"""

import asyncio
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from typing import Any

from shvatka.infrastructure.db.dao.complex.game_play import GamePlayerDaoImpl

SECOND_REQUEST_WAIT = 0.5
"""How long the second request is given to (wrongly) get past the first one."""


@dataclass
class CommitHeldDao(GamePlayerDaoImpl):
    """Stops right before the commit until the test lets it go."""

    reached_commit: asyncio.Event = field(default_factory=asyncio.Event)
    may_commit: asyncio.Event = field(default_factory=asyncio.Event)

    async def commit(self) -> None:
        self.reached_commit.set()
        await self.may_commit.wait()
        await super().commit()


async def second_waited_for_first(
    held: CommitHeldDao,
    first: Callable[[], Coroutine[Any, Any, object]],
    second: Callable[[], Coroutine[Any, Any, object]],
) -> bool:
    """Run ``first`` up to its commit, start ``second``, then let ``first`` commit.

    :return: whether ``second`` was still waiting when ``first`` was let go.
    """
    async with asyncio.TaskGroup() as tg:
        tg.create_task(first())
        await asyncio.wait_for(held.reached_commit.wait(), timeout=10)
        second_task = tg.create_task(second())
        await asyncio.sleep(SECOND_REQUEST_WAIT)
        waited = not second_task.done()
        held.may_commit.set()
    return waited
