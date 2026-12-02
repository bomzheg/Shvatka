from datetime import UTC, datetime

import pytest

from shvatka.core.games.drafts import (
    GameDraft,
    GameDraftState,
    check_draft_payload,
    check_draft_version,
)
from shvatka.core.utils.exceptions import GameDraftNotCorrect


def make_draft(base_scenario_version: int) -> GameDraft:
    return GameDraft(
        game_id=1,
        payload={"name": "g", "levels": []},
        version=3,
        base_scenario_version=base_scenario_version,
        updated_at=datetime(2026, 12, 2, tzinfo=UTC),
        updated_by_id=7,
    )


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "", "levels": []},
        # what the levels hold is not looked at
        {"name": "g", "levels": [{"id": "", "conditions": None}, "not even a dict"]},
        {"name": "g", "levels": [], "__model_version__": 1, "files": []},
    ],
)
def test_draft_payload_loose_shape_accepted(payload: dict):
    assert check_draft_payload(payload) is payload


@pytest.mark.parametrize(
    "payload",
    [
        [],
        "draft",
        None,
        {"levels": []},
        {"name": 1, "levels": []},
        {"name": "g"},
        {"name": "g", "levels": {}},
    ],
)
def test_draft_payload_without_shape_refused(payload: object):
    with pytest.raises(GameDraftNotCorrect):
        check_draft_payload(payload)


def test_negative_version_refused():
    check_draft_version(0)
    with pytest.raises(GameDraftNotCorrect):
        check_draft_version(-1)


def test_draft_state_staleness():
    assert not GameDraftState(scenario_version=4, draft=None).is_stale
    assert not GameDraftState(scenario_version=4, draft=make_draft(4)).is_stale
    assert GameDraftState(scenario_version=5, draft=make_draft(4)).is_stale
