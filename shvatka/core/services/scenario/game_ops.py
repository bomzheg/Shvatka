from adaptix import Retort
from adaptix.load_error import LoadExceptionGroup

from shvatka.core.interfaces.dal.game import GameConditionsWriter
from shvatka.core.models import dto
from shvatka.core.models.dto import scn
from shvatka.core.utils import exceptions


def parse_game(game: scn.RawGameScenario, retort: Retort) -> scn.GameScenario:
    return retort.load(game.scn, scn.GameScenario)


def parse_uploaded_game(game: scn.RawGameScenario, retort: Retort) -> scn.UploadedGameScenario:
    try:
        return retort.load(game.scn, scn.UploadedGameScenario)
    except LoadExceptionGroup as e:
        # adaptix collects what a field loader raised: a rule of the scenario
        # (level, game keys) has to reach the author as itself
        domain_errors, _ = e.split(exceptions.SHError)
        if domain_errors is None:
            raise
        raise _first_error(domain_errors) from e


def _first_error(group: BaseExceptionGroup) -> BaseException:
    first = group.exceptions[0]
    if isinstance(first, BaseExceptionGroup):
        return _first_error(first)
    return first


def serialize(game: scn.FullGameScenario, retort: Retort) -> dict:
    return retort.dump(game)


def split_changes(raw_scn: dict, retort: Retort) -> tuple[dict, scn.ScenarioChanges]:
    document = {key: value for key, value in raw_scn.items() if key != scn.CHANGES_KEY}
    raw_changes = raw_scn.get(scn.CHANGES_KEY)
    if not raw_changes:
        return document, scn.ScenarioChanges()
    return document, retort.load(raw_changes, scn.ScenarioChanges)


async def save_game_conditions(
    game: dto.Game,
    document: dict,
    game_scn: scn.GameScenario,
    dao: GameConditionsWriter,
) -> None:
    if scn.GAME_CONDITIONS_KEY not in document:
        # the web editor has no game-wide keys yet (SHEP-0020 phase 4): a document
        # without the key keeps the ones the game has, the levels still mustn't repeat them
        scn.check_no_keys_overlap(game_scn.levels, await dao.get_game_conditions(game.id))
        return
    await dao.set_game_conditions(game.id, game_scn.game_conditions)
    if guids := game_scn.game_conditions.get_guids():
        await dao.add_game_files(game.id, await dao.get_ids_by_guids(guids))
