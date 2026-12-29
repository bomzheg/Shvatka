"""Which levels can be reached from which (SHEP-0004)."""

from typing import Self

from shvatka.core.models import dto
from shvatka.core.models.dto import action


class RoutingGraph:
    def __init__(self, edges: dict[int, set[int]]) -> None:
        self.reachable = {level: _walk(level, edges) for level in edges}

    @classmethod
    def from_game(cls, game: dto.FullGame) -> Self:
        return cls({number: _next_levels(game, number) for number in range(len(game.levels))})

    def reaches(self, from_: int, to: int) -> bool:
        """A level reaches itself only through a cycle."""
        return to in self.reachable.get(from_, ())


def get_targets(game: dto.FullGame, number: int, effects: action.Effects) -> list[int | None]:
    """Where a team goes when it leaves the level; None is the finish of the game."""
    if effects.next_level is None:
        return [number + 1 if number + 1 < len(game.levels) else None]
    if not effects.next_level:
        return [None]
    return [*game.get_level_numbers(effects.next_level)]


def _next_levels(game: dto.FullGame, number: int) -> set[int]:
    scenario = game.levels[number].scenario
    exits = [effects for effects in scenario.get_effects() if effects.moves_team()]
    names = {name for effects in exits for name in effects.next_level or ()}
    next_levels = {i for i, level in enumerate(game.levels) if level.name_id in names}
    goes_in_order = bool(scenario.conditions.get_default_key_conditions()) or any(
        effects.next_level is None for effects in exits
    )
    if goes_in_order and number + 1 < len(game.levels):
        next_levels.add(number + 1)
    return next_levels


def _walk(start: int, edges: dict[int, set[int]]) -> set[int]:
    seen: set[int] = set()
    queue = [start]
    while queue:
        new = edges.get(queue.pop(), set()) - seen
        seen |= new
        queue.extend(new)
    return seen
