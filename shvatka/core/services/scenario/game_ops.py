import logging
from collections.abc import Iterator
from dataclasses import dataclass, field

from adaptix import Retort
from adaptix.load_error import LoadError

from shvatka.core.interfaces.dal.game import GameWideWriter
from shvatka.core.models import dto
from shvatka.core.models.dto import scn
from shvatka.core.utils import exceptions

logger = logging.getLogger(__name__)


def parse_game(game: scn.RawGameScenario, retort: Retort) -> scn.GameScenario:
    return retort.load(game.scn, scn.GameScenario)


def parse_uploaded_game(game: scn.RawGameScenario, retort: Retort) -> scn.UploadedGameScenario:
    try:
        return retort.load(game.scn, scn.UploadedGameScenario)
    except LoadError as e:
        raise _scenario_error(e) from e
    except exceptions.SHError as e:
        # the root model checks its parts together in __post_init__ (game keys
        # against level keys), and adaptix has no loader above it to wrap that
        raise exceptions.ScenarioErrors(errors=[e]) from e


@dataclass(frozen=True)
class LoadErrors:
    domain: list[exceptions.SHError] = field(default_factory=list)
    """Broken rules of the scenario: the author is shown every one."""
    other: list[BaseException] = field(default_factory=list)
    """Anything else: never shown to the author, only logged."""


def _scenario_error(error: LoadError) -> exceptions.ScenarioErrors:
    # adaptix collects what the loaders raised: every broken rule of the scenario
    # reaches the author, anything else is logged and only counted as "can't load"
    errors = _split(error)
    for other in errors.other:
        logger.warning("scenario can't be loaded", exc_info=other)
    return exceptions.ScenarioErrors(errors=errors.domain)


def _split(error: BaseException) -> LoadErrors:
    result = LoadErrors()
    for leaf in _leaves(error):
        if isinstance(leaf, exceptions.SHError):
            result.domain.append(leaf)
        else:
            result.other.append(leaf)
    return result


def _leaves(error: BaseException) -> Iterator[BaseException]:
    if isinstance(error, BaseExceptionGroup):
        for inner in error.exceptions:
            yield from _leaves(inner)
    else:
        yield error


def serialize(game: scn.FullGameScenario, retort: Retort) -> dict:
    return retort.dump(game)


def split_changes(raw_scn: dict, retort: Retort) -> tuple[dict, scn.ScenarioChanges]:
    document = {key: value for key, value in raw_scn.items() if key != scn.CHANGES_KEY}
    raw_changes = raw_scn.get(scn.CHANGES_KEY)
    if not raw_changes:
        return document, scn.ScenarioChanges()
    return document, retort.load(raw_changes, scn.ScenarioChanges)


async def save_game_wide(
    game: dto.Game,
    document: dict,
    game_scn: scn.GameScenario,
    dao: GameWideWriter,
) -> None:
    if scn.GAME_WIDE_KEY not in document:
        # the web editor has no game-wide part yet (SHEP-0020 phase 4): a document
        # without it keeps the game's, and its levels still mustn't repeat those keys
        scn.check_game_wide_not_in_levels(game_scn.levels, await dao.get_game_wide(game.id))
        return
    await dao.set_game_wide(game.id, game_scn.game_wide)
    if guids := game_scn.game_wide.get_guids():
        await dao.add_game_files(game.id, await dao.get_ids_by_guids(guids))
