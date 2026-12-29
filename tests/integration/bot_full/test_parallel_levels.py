"""While a team has several levels open, the bot says which one a message is about."""

import uuid

import pytest
from aiogram.client.session.base import BaseSession
from dishka import AsyncContainer

from shvatka.core.models import dto
from shvatka.core.models.dto import action, hints
from shvatka.core.views.game import ShowEffects
from shvatka.infrastructure.scheduler.dto import SchedulerContainer
from shvatka.tgbot.services.bot_rights import ChatRights
from shvatka.tgbot.views.game import BotView
from tests.integration.bot_full.test_pinner import requests


@pytest.mark.asyncio
@pytest.mark.parametrize("parallel", [True, False])
async def test_timer_effects_name_their_level(
    parallel: bool,
    game: dto.FullGame,
    gryffindor: dto.Team,
    dishka_request: AsyncContainer,
    bot_session: BaseSession,
):
    view = await dishka_request.get(BotView)
    chat_id = gryffindor.get_chat_id()
    assert chat_id is not None
    view.pinner.rights.save(chat_id, ChatRights(can_pin_messages=False, can_manage_tags=False))
    effects = action.Effects(
        id=uuid.uuid4(), bonus_minutes=2, hints_=[hints.TextHint(text="за рекой")]
    )

    await view.show(
        [
            ShowEffects(
                team=gryffindor,
                effects=effects,
                input_container=SchedulerContainer(),
                level=game.levels[1] if parallel else None,
            )
        ]
    )

    prefix = "Уровень №2. " if parallel else ""
    assert [request.text for request in requests(bot_session, "sendMessage")] == [
        f"{prefix}Бонус: 2.00 мин.",
        f"{prefix}Бонусная подсказка",
        "за рекой",
    ]
