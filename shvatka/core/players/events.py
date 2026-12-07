from typing import Protocol

from shvatka.core.interfaces.bus import EventRouter, OneTimeTokenUsed


class UsedOneTimeTokenInteractor(Protocol):
    async def __call__(self, event: OneTimeTokenUsed) -> None:
        raise NotImplementedError


router = EventRouter()
# a protocol: each container binds its own implementation
router.register(OneTimeTokenUsed, UsedOneTimeTokenInteractor)  # type: ignore[type-abstract]
