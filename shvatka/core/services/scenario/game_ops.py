import logging
from collections.abc import Iterator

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


def _scenario_error(error: LoadError) -> exceptions.SHError:
    # adaptix collects what the loaders raised: every broken rule of the scenario
    # reaches the author as itself, anything else is only logged, never shown
    domain: BaseExceptionGroup | None = None
    other: BaseException | None = error
    if isinstance(error, BaseExceptionGroup):
        domain, other = error.split(exceptions.SHError)
    if other is not None:
        logger.warning("scenario can't be loaded", exc_info=other)
    found = list(_leaves(domain)) if domain is not None else []
    if not found:
        return exceptions.ScenarioNotCorrect(text="scenario can't be loaded")
    if len(found) == 1:
        return found[0]
    return exceptions.ScenarioErrors(errors=found)


def _leaves(group: BaseExceptionGroup) -> Iterator[exceptions.SHError]:
    for error in group.exceptions:
        if isinstance(error, BaseExceptionGroup):
            yield from _leaves(error)
        elif isinstance(error, exceptions.SHError):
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
