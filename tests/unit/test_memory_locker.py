from types import SimpleNamespace
from typing import cast

import pytest

from shvatka.core.models import dto
from shvatka.infrastructure.db.dao.memory.locker import MemoryLockFactory


def player(id_: int) -> dto.Player:
    return cast(dto.Player, SimpleNamespace(id=id_))


@pytest.mark.asyncio
async def test_same_lock():
    locker = MemoryLockFactory()
    assert locker.lock_player(player(1)) is locker.lock_player(player(1))


@pytest.mark.asyncio
async def test_other_lock():
    locker = MemoryLockFactory()
    assert locker.lock_player(player(1)) is not locker.lock_player(player(2))
