"""Scenarios of version 1 are read as version 2 (SHEP-0004)."""

import uuid

import pytest
from adaptix import Retort

from shvatka.core.models.dto import action, scn

EFFECTS_ID = str(uuid.UUID("019d16d6-95f5-7c85-bae6-7a1a849300bb"))


def level(id_: str, version: int, **effects) -> dict:
    return {
        "id": id_,
        "__model_version__": version,
        "time_hints": [{"time": 0, "hint": [{"type": "text", "text": "hint"}]}],
        "conditions": [
            {"type": "WIN_KEY", "keys": ["SH1"]},
            {"type": "EFFECTS_KEY", "keys": ["SH2"], "effects": {"id": EFFECTS_ID, **effects}},
        ],
    }


@pytest.mark.parametrize(
    "model",
    [scn.GameScenario, scn.FullGameScenario, scn.UploadedGameScenario, scn.ParsedGameScenario],
)
def test_version_1_is_read_as_version_2(retort: Retort, model: type[scn.GameScenario]):
    document = {
        "name": "game",
        "__model_version__": 1,
        "levels": [level("first", 1, level_up=True, next_level="second"), level("second", 1)],
        "files": [],
    }

    game = retort.load(document, model)

    assert game.__model_version__ == 2
    assert [lvl.__model_version__ for lvl in game.levels] == [2, 2]
    assert [e.next_level for e in game.levels[0].get_effects()] == [["second"]]
    assert retort.load(retort.dump(game, model), model) == game


@pytest.mark.parametrize(
    ("effects", "expected"),
    [
        ({"level_up": True, "next_level": "x"}, ["x"]),
        ({"level_up": True, "next_level": None}, None),
        ({"level_up": True}, None),
        # version 1 ignored it, version 2 would open the level
        ({"level_up": False, "next_level": "x"}, None),
        ({"next_level": "x"}, None),
        ({"level_up": False, "next_level": ["x"]}, ["x"]),
        ({"level_up": True, "next_level": ["x", "y"]}, ["x", "y"]),
        ({"level_up": True, "next_level": []}, []),
    ],
)
def test_next_level_is_read(retort: Retort, effects: dict, expected: list[str] | None):
    assert retort.load({"id": EFFECTS_ID, **effects}, action.Effects).next_level == expected
