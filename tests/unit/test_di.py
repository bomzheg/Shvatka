import inspect
from collections.abc import Callable
from typing import Any

import pytest
from dishka import STRICT_VALIDATION, Provider, Scope, make_async_container

from shvatka.api.app.dependencies import get_api_providers
from shvatka.infrastructure.bus.routing import ROUTERS
from shvatka.main_factory import get_root_app_providers
from shvatka.tgbot.main_factory import get_bot_providers
from tests.fixtures.di import get_test_providers


@pytest.mark.parametrize(
    "providers_factory",
    [
        pytest.param(lambda: get_api_providers("SHVATKA_PATH"), id="api"),
        pytest.param(lambda: get_bot_providers("SHVATKA_PATH"), id="bot"),
        pytest.param(lambda: get_root_app_providers("SHVATKA_PATH"), id="root"),
        pytest.param(get_test_providers, id="tests"),
    ],
)
def test_container_can_be_built(providers_factory: Callable[[], list[Provider]]):
    make_async_container(
        *providers_factory(), event_handlers_probe(), validation_settings=STRICT_VALIDATION
    )


class EventHandlersProbe:
    pass


def event_handlers_probe() -> Provider:
    """Depends on every event handler, so validation fails if a container can't build one."""
    handlers = {h for router in ROUTERS for h in router.handlers.values()}
    params = [
        inspect.Parameter(f"handler_{i}", inspect.Parameter.KEYWORD_ONLY, annotation=handler)
        for i, handler in enumerate(handlers)
    ]

    def probe(**_: Any) -> EventHandlersProbe:
        return EventHandlersProbe()

    probe.__signature__ = inspect.Signature(  # type: ignore[attr-defined]
        params, return_annotation=EventHandlersProbe
    )
    probe.__annotations__ = {p.name: p.annotation for p in params} | {"return": EventHandlersProbe}
    provider = Provider(scope=Scope.REQUEST)
    provider.provide(probe)
    return provider
