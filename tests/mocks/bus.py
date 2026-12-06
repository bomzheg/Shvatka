from shvatka.core.interfaces.bus import Bus, Event


class BusMock(Bus):
    def __init__(self) -> None:
        self.events: list[Event] = []

    async def submit(self, event: Event) -> None:
        self.events.append(event)
