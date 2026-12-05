import pytest
from adaptix import Retort

from shvatka.core.models.dto import scn
from shvatka.core.services.scenario.game_ops import split_changes
from shvatka.core.utils import exceptions


def changes(*pairs: tuple[str, str]) -> scn.ScenarioChanges:
    return scn.ScenarioChanges([scn.LevelRename(old=old, new=new) for old, new in pairs])


SAVED = {"start": 1, "middle": 2, "final": 3}


def test_no_changes_matches_by_name():
    matched = scn.match_saved_levels(
        saved_levels=SAVED, new_level_ids=["start", "final", "extra"], changes=changes()
    )
    assert matched == [1, 3, None]


def test_rename_keeps_the_row():
    matched = scn.match_saved_levels(
        saved_levels=SAVED, new_level_ids=["start", "finale"], changes=changes(("final", "finale"))
    )
    assert matched == [1, 3]


def test_swap_needs_no_temporary_name():
    matched = scn.match_saved_levels(
        saved_levels=SAVED,
        new_level_ids=["final", "start"],
        changes=changes(("start", "final"), ("final", "start")),
    )
    assert matched == [1, 3]


def test_name_renamed_away_gets_a_new_row():
    matched = scn.match_saved_levels(
        saved_levels=SAVED, new_level_ids=["finale", "final"], changes=changes(("final", "finale"))
    )
    assert matched == [3, None]


def test_rename_of_unknown_level_refused():
    with pytest.raises(exceptions.GameError):
        scn.match_saved_levels(
            saved_levels=SAVED, new_level_ids=["x"], changes=changes(("missing", "x"))
        )


def test_rename_to_level_not_in_scenario_refused():
    with pytest.raises(exceptions.GameError):
        scn.match_saved_levels(
            saved_levels=SAVED, new_level_ids=["start"], changes=changes(("final", "finale"))
        )


@pytest.mark.parametrize(
    "pairs",
    [
        (("start", "a"), ("start", "b")),
        (("start", "a"), ("final", "a")),
    ],
)
def test_contradicting_renames_refused(pairs: tuple[tuple[str, str], ...]):
    with pytest.raises(exceptions.GameError):
        changes(*pairs)


def test_split_changes(retort: Retort):
    raw = {
        "name": "game",
        "levels": [],
        "__changes__": {"level_rename": [{"old": "final", "new": "finale"}]},
    }
    document, parsed = split_changes(raw, retort)
    assert document == {"name": "game", "levels": []}
    assert parsed == changes(("final", "finale"))
    assert "__changes__" in raw


def test_split_without_changes(retort: Retort):
    document, parsed = split_changes({"name": "game", "levels": []}, retort)
    assert document == {"name": "game", "levels": []}
    assert parsed == scn.ScenarioChanges()
