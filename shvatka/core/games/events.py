from shvatka.core.games.release_interactors import (
    ClearReleasePostInteractor,
    SaveReleasePostInteractor,
)
from shvatka.core.interfaces.bus import EventRouter, ReleasePosted, ReleaseTakenDown

router = EventRouter()
router.register(ReleasePosted, SaveReleasePostInteractor)
router.register(ReleaseTakenDown, ClearReleasePostInteractor)
