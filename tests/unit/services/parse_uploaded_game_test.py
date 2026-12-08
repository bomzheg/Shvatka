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

    with pytest.raises(exceptions.GameConditionsError):
        parse_uploaded_game(scn.RawGameScenario(scn=document, files={}), retort)


def test_valid_document_is_parsed(document: dict, retort: Retort):
    game = parse_uploaded_game(scn.RawGameScenario(scn=document, files={}), retort)

    assert game.game_wide.is_empty()
