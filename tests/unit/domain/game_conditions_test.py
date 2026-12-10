import uuid

import pytest
from adaptix import Retort

from shvatka.core.models import enums
from shvatka.core.models.dto import action, hints, scn
from shvatka.core.utils import exceptions


def game_key(*keys: str, **effects) -> action.GameKeyEffectsCondition:
    return action.GameKeyEffectsCondition(
        keys=keys,
        effects=action.Effects(id=uuid.uuid4(), **effects),
    )


def level_bonus_key(*keys: str, effects_id: uuid.UUID | None = None) -> action.KeyEffectsCondition:
    return action.KeyEffectsCondition(
        keys=keys,
        effects=action.Effects(id=effects_id or uuid.uuid4(), bonus_minutes=1),
    )


def level(
    id_: str, *keys: str, bonus_keys: tuple[str, ...] = (), effects_id: uuid.UUID | None = None
) -> scn.LevelScenario:
    conditions: list[action.AnyCondition] = [action.KeyWinCondition(keys)]
    if bonus_keys:
        conditions.append(level_bonus_key(*bonus_keys, effects_id=effects_id))
    return scn.LevelScenario(
        id=id_,
        time_hints=scn.HintsList([hints.TimeHint(time=0, hint=[hints.TextHint(text="hint")])]),
        conditions=scn.Conditions(conditions),
        __model_version__=1,
    )


def game_scn(*game_conditions: action.GameKeyEffectsCondition) -> scn.GameScenario:
    return scn.GameScenario(
        name="game",
        levels=[level("first", "SH1", bonus_keys=("SHB1",)), level("second", "SH2")],
        __model_version__=1,
        game_wide=scn.GameWideScenario(conditions=scn.GameConditions(game_conditions)),
    )


def state(typed: set[str]) -> action.InMemoryKeyStateHolder:
    return action.InMemoryKeyStateHolder(typed_correct=typed, all_typed=typed)


def test_game_without_game_conditions():
    game = scn.GameScenario(name="game", levels=[level("first", "SH1")], __model_version__=1)
    assert game.game_wide.is_empty()


def test_bonus_minutes_and_hints_are_allowed():
    game = game_scn(
        game_key("SHG1", bonus_minutes=5),
        game_key("SHG2", hints_=[hints.TextHint(text="bonus")]),
    )
    assert game.game_wide.conditions.get_keys() == {"SHG1", "SHG2"}


@pytest.mark.parametrize(
    "effects",
    [
        pytest.param({"level_up": True}, id="level up"),
        pytest.param({"level_up": True, "next_level": "second"}, id="routed level up"),
        pytest.param({"next_level": "second", "bonus_minutes": 1}, id="next level only"),
    ],
)
def test_navigation_is_rejected(effects: dict):
    with pytest.raises(exceptions.GameConditionsError):
        game_scn(game_key("SHG1", **effects))


def test_key_repeated_in_game_conditions_is_rejected():
    with pytest.raises(exceptions.GameConditionsError):
        game_scn(game_key("SHG1", bonus_minutes=1), game_key("SHG2", "SHG1", bonus_minutes=2))


def test_effects_id_repeated_in_game_conditions_is_rejected():
    first = game_key("SHG1", bonus_minutes=1)
    second = action.GameKeyEffectsCondition(keys=("SHG2",), effects=first.effects)
    with pytest.raises(exceptions.GameConditionsError):
        game_scn(first, second)


@pytest.mark.parametrize("key", ["SH2", "SHB1"], ids=["win key", "level bonus key"])
def test_key_of_a_level_is_rejected(key: str):
    with pytest.raises(exceptions.GameConditionsError):
        game_scn(game_key(key, bonus_minutes=1))


def test_effects_id_of_a_level_is_rejected():
    game_wide_key = game_key("SHG1", bonus_minutes=1)
    with pytest.raises(exceptions.GameConditionsError):
        scn.GameScenario(
            name="game",
            levels=[
                level("first", "SH1", bonus_keys=("SHB1",), effects_id=game_wide_key.effects.id)
            ],
            __model_version__=1,
            game_wide=scn.GameWideScenario(conditions=scn.GameConditions([game_wide_key])),
        )


def test_files_of_game_conditions_must_be_saved():
    game = game_scn(game_key("SHG1", hints_=[hints.PhotoHint(file_guid="guid")]))
    with pytest.raises(exceptions.FileNotFound):
        scn.check_all_files_saved(game, set())
    scn.check_all_files_saved(game, {"guid"})
    assert game.game_wide.conditions.get_guids() == ["guid"]


def test_correct_game_key():
    conditions = scn.GameConditions([game_key("SHG1", bonus_minutes=5)])

    decision = conditions.check(action.TypedKeyAction(key="SHG1"), state(set()))

    assert isinstance(decision, action.KeyEffectsDecision)
    assert decision.key_type == enums.KeyType.game_bonus
    assert not decision.duplicate
    assert decision.effects.bonus_minutes == 5


def test_game_key_typed_again_is_duplicate():
    conditions = scn.GameConditions([game_key("SHG1", bonus_minutes=5)])

    decision = conditions.check(action.TypedKeyAction(key="SHG1"), state({"SHG1"}))

    assert isinstance(decision, action.TypedKeyDecision)
    assert not isinstance(decision, action.KeyEffectsDecision)
    assert decision.key_type == enums.KeyType.game_bonus
    assert decision.duplicate


def test_game_key_of_several_keys_gives_effects_once_all_typed():
    conditions = scn.GameConditions([game_key("SHG1", "SHG2", bonus_minutes=5)])

    first = conditions.check(action.TypedKeyAction(key="SHG1"), state(set()))
    second = conditions.check(action.TypedKeyAction(key="SHG2"), state({"SHG1"}))

    assert type(first) is action.TypedKeyDecision
    assert first.key_type == enums.KeyType.game_bonus
    assert isinstance(second, action.KeyEffectsDecision)
    assert second.key_type == enums.KeyType.game_bonus


def test_unknown_key_is_wrong():
    conditions = scn.GameConditions([game_key("SHG1", bonus_minutes=5)])

    decision = conditions.check(action.TypedKeyAction(key="SHWRONG"), state(set()))

    assert isinstance(decision, action.WrongKeyDecision)


def test_the_condition_that_knows_the_key_decides():
    conditions = scn.GameConditions(
        [game_key("SHG1", bonus_minutes=5), game_key("SHG2", bonus_minutes=7)]
    )

    decision = conditions.check(action.TypedKeyAction(key="SHG2"), state(set()))

    assert isinstance(decision, action.KeyEffectsDecision)
    assert decision.effects.bonus_minutes == 7


def test_no_game_conditions_decide_nothing():
    decision = scn.GameConditions().check(action.TypedKeyAction(key="SHG1"), state(set()))

    assert isinstance(decision, action.NotImplementedActionDecision)


def test_serialization_round_trip(retort: Retort):
    game = game_scn(game_key("SHG2", "SHG1", bonus_minutes=5))

    dumped = retort.dump(game, scn.GameScenario)
    loaded = retort.load(dumped, scn.GameScenario)

    assert dumped["game_wide"]["conditions"][0]["keys"] == ["SHG2", "SHG1"]
    assert loaded.game_wide == game.game_wide


def test_scenario_without_game_wide_part_loads(retort: Retort):
    dumped = retort.dump(game_scn(), scn.GameScenario)
    del dumped["game_wide"]

    assert retort.load(dumped, scn.GameScenario).game_wide.is_empty()


def test_game_wide_part_without_conditions_loads(retort: Retort):
    dumped = retort.dump(game_scn(), scn.GameScenario)
    dumped["game_wide"] = {}

    assert retort.load(dumped, scn.GameScenario).game_wide.is_empty()
