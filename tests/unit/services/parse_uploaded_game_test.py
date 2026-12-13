import copy
from pathlib import Path

import pytest
import yaml
from adaptix import Retort

from shvatka.core.models.dto import scn
from shvatka.core.services.scenario.game_ops import parse_uploaded_game
from shvatka.core.utils import exceptions


@pytest.fixture
def document(fixtures_resource_path: Path) -> dict:
    with (fixtures_resource_path / "simple_scn.yml").open(encoding="utf8") as f:
        return yaml.safe_load(f)


def test_error_of_game_keys_reaches_the_author(document: dict, retort: Retort):
    document = copy.deepcopy(document)
    document[scn.GAME_WIDE_KEY] = {
        "conditions": [
            {
                "type": "EFFECTS_KEY",
                "keys": ["SHGAME"],
                "effects": {"id": "019d16d6-95f5-7c85-bae6-7a1a84932ac9", "level_up": True},
            }
        ]
    }

    with pytest.raises(exceptions.ScenarioErrors) as e:
        parse_uploaded_game(scn.RawGameScenario(scn=document, files={}), retort)

    assert [type(error) for error in e.value.errors] == [exceptions.GameConditionsError]
    assert e.value.notify_user == e.value.errors[0].notify_user


def test_game_key_repeating_a_level_key_reaches_the_author(document: dict, retort: Retort):
    # checked by the root model itself, above any loader adaptix wraps
    document = copy.deepcopy(document)
    document[scn.GAME_WIDE_KEY] = {
        "conditions": [
            {
                "type": "EFFECTS_KEY",
                "keys": ["SHOOT"],
                "effects": {"id": "019d16d6-95f5-7c85-bae6-7a1a84932ac9", "bonus_minutes": 1},
            }
        ]
    }

    with pytest.raises(exceptions.ScenarioErrors) as e:
        parse_uploaded_game(scn.RawGameScenario(scn=document, files={}), retort)

    assert [type(error) for error in e.value.errors] == [exceptions.GameConditionsError]


def test_every_broken_rule_reaches_the_author(document: dict, retort: Retort):
    document = copy.deepcopy(document)
    document[scn.GAME_WIDE_KEY] = {
        "conditions": [
            {
                "type": "EFFECTS_KEY",
                "keys": ["SHGAME"],
                "effects": {"id": "019d16d6-95f5-7c85-bae6-7a1a84932ac9", "level_up": True},
            }
        ]
    }
    # two default win conditions: a broken rule of the level
    document["levels"][0]["conditions"].append({"type": "WIN_KEY", "keys": ["SHANOTHER"]})

    with pytest.raises(exceptions.ScenarioErrors) as e:
        parse_uploaded_game(scn.RawGameScenario(scn=document, files={}), retort)

    assert {type(error) for error in e.value.errors} == {
        exceptions.GameConditionsError,
        exceptions.LevelError,
    }


def test_malformed_document_is_not_shown_as_is(document: dict, retort: Retort):
    document = copy.deepcopy(document)
    document["levels"] = "not a list"

    with pytest.raises(exceptions.ScenarioErrors) as e:
        parse_uploaded_game(scn.RawGameScenario(scn=document, files={}), retort)

    assert e.value.errors == []
    assert e.value.notify_user == exceptions.ScenarioErrors.notify_user


def test_what_is_not_a_broken_rule_is_logged(
    document: dict, retort: Retort, caplog: pytest.LogCaptureFixture
):
    document = copy.deepcopy(document)
    document["levels"] = "not a list"

    with pytest.raises(exceptions.ScenarioErrors):
        parse_uploaded_game(scn.RawGameScenario(scn=document, files={}), retort)

    logged = [r for r in caplog.records if r.getMessage() == "scenario can't be loaded"]
    assert logged
    assert all(r.exc_info is not None for r in logged)


def test_errors_are_given_to_the_client():
    error = exceptions.ScenarioErrors(
        errors=[exceptions.LevelError(text="broken"), exceptions.GameConditionsError(text="bad")]
    )

    assert error.get_properties()["errors"] == [
        {"type": "LevelError", "text": "broken", "description": "Ошибка связанная с уровнем"},
        {
            "type": "GameConditionsError",
            "text": "bad",
            "description": "Ошибка в бонусных ключах игры",
        },
    ]


def test_valid_document_is_parsed(document: dict, retort: Retort):
    game = parse_uploaded_game(scn.RawGameScenario(scn=document, files={}), retort)

    assert game.game_wide.is_empty()
