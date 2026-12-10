import logging
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from typing import overload
from uuid import UUID

from shvatka.core.models.dto import action, hints
from shvatka.core.utils import exceptions

logger = logging.getLogger(__name__)


class GameConditions(Sequence[action.GameKeyEffectsCondition]):
    def __init__(self, conditions: Iterable[action.GameKeyEffectsCondition] = ()) -> None:
        self.conditions: list[action.GameKeyEffectsCondition] = list(conditions)
        self.validate(self.conditions)

    @staticmethod
    def validate(conditions: Sequence[action.GameKeyEffectsCondition]) -> None:
        keys: set[action.SHKey] = set()
        effects_ids: set[UUID] = set()
        for condition in conditions:
            if not isinstance(condition, action.GameKeyEffectsCondition):
                raise exceptions.GameConditionsError(
                    text=f"game conditions can be only effects keys, got {type(condition)}"
                )
            if condition.effects.level_up or condition.effects.next_level is not None:
                raise exceptions.GameConditionsError(
                    text="game-wide keys can't move a team: level up isn't allowed",
                    notify_user="Бонусный ключ игры не может переводить на другой уровень",
                    confidential=f"{condition.keys}",
                )
            if repeated := keys.intersection(condition.get_keys()):
                raise exceptions.GameConditionsError(
                    text="game-wide keys exist multiple times",
                    notify_user="Бонусный ключ игры указан несколько раз",
                    confidential=f"{repeated}",
                )
            keys.update(condition.get_keys())
            if condition.effects.id in effects_ids:
                raise exceptions.GameConditionsError(
                    text=f"there are duplicate effects with id {condition.effects.id}"
                )
            effects_ids.add(condition.effects.id)

    def check(self, action_: action.Action, state: action.StateHolder) -> action.Decision:
        decisions = action.Decisions([c.check(action_, state) for c in self.conditions])
        key_decisions = decisions.get_implemented().get_all(
            action.TypedKeyDecision, action.WrongKeyDecision
        )
        if not key_decisions:
            return action.NotImplementedActionDecision()
        if significant := key_decisions.get_significant():
            return significant.get_exactly_one("game-wide")
        if duplicate_correct := key_decisions.get_all(action.TypedKeyDecision):
            return duplicate_correct.get_exactly_one("game-wide")
        return key_decisions[0]

    def get_keys(self) -> set[action.SHKey]:
        return {key for condition in self.conditions for key in condition.get_keys()}

    def get_effects(self) -> list[action.Effects]:
        return [condition.effects for condition in self.conditions]

    def get_hints(self) -> list[hints.AnyHint]:
        return [h for effects in self.get_effects() for h in effects.hints_]

    def get_guids(self) -> list[str]:
        return [guid for effects in self.get_effects() for guid in effects.get_guids()]

    @overload
    def __getitem__(self, index: int) -> action.GameKeyEffectsCondition:
        return self.conditions[index]

    @overload
    def __getitem__(self, index: slice) -> Sequence[action.GameKeyEffectsCondition]:
        return self.conditions[index]

    def __getitem__(self, index):
        return self.conditions[index]

    def __iter__(self) -> Iterator[action.GameKeyEffectsCondition]:
        return iter(self.conditions)

    def __len__(self) -> int:
        return len(self.conditions)

    def __repr__(self) -> str:
        return repr(self.conditions)

    def __eq__(self, other) -> bool:
        if isinstance(other, GameConditions):
            return self.conditions == other.conditions
        if isinstance(other, list):
            return self.conditions == other
        return NotImplemented


@dataclass
class GameWideScenario:
    # an object, not the bare list: the next game-wide property is one more key
    conditions: GameConditions = field(default_factory=GameConditions)

    def is_empty(self) -> bool:
        return not self.conditions

    def check(self, action_: action.Action, state: action.StateHolder) -> action.Decision:
        return self.conditions.check(action_, state)

    def get_keys(self) -> set[action.SHKey]:
        return self.conditions.get_keys()

    def get_effects(self) -> list[action.Effects]:
        return self.conditions.get_effects()

    def get_hints(self) -> list[hints.AnyHint]:
        return self.conditions.get_hints()

    def get_guids(self) -> list[str]:
        return self.conditions.get_guids()
