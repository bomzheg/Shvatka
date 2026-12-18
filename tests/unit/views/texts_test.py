import uuid

import pytest

from shvatka.core.models.dto import action, hints
from shvatka.core.views.texts import render_effects

EFFECTS_ID = uuid.UUID("019d16d6-95f5-7c85-bae6-7a1a84932b01")


@pytest.mark.parametrize(
    ("bonus_minutes", "expected"),
    [
        (4, "+4💰"),
        (1.5, "+1.5💰"),
        (-3, "-3💸"),
        (0, ""),
    ],
)
def test_effects_show_how_many_minutes(bonus_minutes: float, expected: str):
    effects = action.Effects(id=EFFECTS_ID, bonus_minutes=bonus_minutes)

    assert render_effects(effects) == expected


def test_effects_show_level_up_bonus_and_hints_together():
    effects = action.Effects(
        id=EFFECTS_ID,
        bonus_minutes=2,
        level_up=True,
        hints_=[hints.TextHint(text="бонус")],
    )

    assert render_effects(effects) == "✅+2💰💡[📃]"
