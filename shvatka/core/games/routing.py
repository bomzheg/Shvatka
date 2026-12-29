"""Which levels can be reached from which (SHEP-0004)."""

from typing import Self

from shvatka.core.models import dto


class RoutingGraph:
    def __init__(self, edges: dict[int, set[int]]) -> None:
        self.reachable = {level: _walk(level, edges) for level in edges}

    @classmethod
    def from_game(cls, game: dto.FullGame) -> Self:
        return cls({number: _next_levels(game, number) for number in range(len(game.levels))})

    def reaches(self, from_: int, to: int) -> bool:
        """A level reaches itself only through a cycle."""
        return to in self.reachable.get(from_, ())


def _next_levels(game: dto.FullGame, number: int) -> set[int]:
    scenario = game.levels[number].scenario
    names = {effects.next_level for effects in scenario.get_effects() if effects.level_up}
    if scenario.conditions.get_default_key_conditions():
        names.add(None)
    next_levels = {i for i, level in enumerate(game.levels) if level.name_id in names}
    if None in names and number + 1 < len(game.levels):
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
