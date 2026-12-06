from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from shvatka.core.utils import exceptions

CHANGES_KEY = "__changes__"


@dataclass(frozen=True, slots=True)
class LevelRename:
    old: str
    new: str


@dataclass(frozen=True, slots=True)
class ScenarioChanges:
    # one mapping applied all at once, not a log: `old` is the saved name, `new` the name now

    level_rename: list[LevelRename] = field(default_factory=list)

    def __post_init__(self) -> None:
        olds = [rename.old for rename in self.level_rename]
        news = [rename.new for rename in self.level_rename]
        if len(set(olds)) != len(olds) or len(set(news)) != len(news):
            raise exceptions.GameError(
                text="each level can be renamed only once and to a name of its own",
                notify_user="Переименования уровней противоречат друг другу",
            )


def match_saved_levels[T](
    *,
    saved_levels: Mapping[str, T],
    new_level_ids: Sequence[str],
    changes: ScenarioChanges,
) -> list[T | None]:
    """One entry per new_level_ids item, in the same order.

    None means a new row. A new level taking a name that was renamed away gets one too.
    """
    renamed_from = {rename.new: rename.old for rename in changes.level_rename}
    for rename in changes.level_rename:
        if rename.old not in saved_levels:
            raise exceptions.GameError(
                text=f"can't rename level {rename.old}: there is no such level in the game",
                notify_user=f"В игре нет уровня {rename.old}, чтобы его переименовать",
            )
        if rename.new not in new_level_ids:
            raise exceptions.GameError(
                text=f"level {rename.old} is renamed to {rename.new}, but there is no such level",
                notify_user=f"Уровень {rename.old} переименован в {rename.new}, но такого нет",
            )
    renamed_away = set(renamed_from.values())
    matched: list[T | None] = []
    for level_id in new_level_ids:
        if (old := renamed_from.get(level_id)) is not None:
            matched.append(saved_levels[old])
        elif level_id in renamed_away:
            matched.append(None)
        else:
            matched.append(saved_levels.get(level_id))
    return matched
