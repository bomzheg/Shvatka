import uuid

from adaptix import Retort

from shvatka.core.models.dto import action, scn

RAW_CONDITIONS = [
    {"type": "WIN_KEY", "keys": ["СХЯ", "SHB", "SHA", "СХЯ"]},
    {
        "type": "EFFECTS_KEY",
        "keys": ["SHZ", "SHM", "SHA2"],
        "effects": {"id": str(uuid.uuid4()), "bonus_minutes": 5},
    },
]


def test_keys_keep_the_authors_order_through_load_and_dump(retort: Retort):
    conditions = retort.load(RAW_CONDITIONS, scn.Conditions)

    dumped = retort.dump(conditions, scn.Conditions)

    assert dumped[0]["keys"] == ["СХЯ", "SHB", "SHA"]
    assert dumped[1]["keys"] == ["SHZ", "SHM", "SHA2"]


def test_repeated_keys_collapse_to_the_first():
    condition = action.KeyWinCondition(("SH2", "SH1", "SH2", "SH3", "SH1"))
    assert condition.keys == ("SH2", "SH1", "SH3")


def test_frozen_effects_condition_dedups_too():
    condition = action.KeyEffectsCondition(
        keys=("SHB", "SHB", "SHA"), effects=action.Effects(id=uuid.uuid4())
    )
    assert condition.keys == ("SHB", "SHA")
    assert condition.get_keys() == {"SHA", "SHB"}
