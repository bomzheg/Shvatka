from adaptix import Retort

from shvatka.core.models.dto import scn


def parse_game(game: scn.RawGameScenario, retort: Retort) -> scn.GameScenario:
    return retort.load(game.scn, scn.GameScenario)


def parse_uploaded_game(game: scn.RawGameScenario, retort: Retort) -> scn.UploadedGameScenario:
    return retort.load(game.scn, scn.UploadedGameScenario)


def serialize(game: scn.FullGameScenario, retort: Retort) -> dict:
    return retort.dump(game)


def split_changes(raw_scn: dict, retort: Retort) -> tuple[dict, scn.ScenarioChanges]:
    """Take `__changes__` off a scenario document (SHEP-0017 phase 3)."""
    document = {key: value for key, value in raw_scn.items() if key != scn.CHANGES_KEY}
    raw_changes = raw_scn.get(scn.CHANGES_KEY)
    if not raw_changes:
        return document, scn.ScenarioChanges()
    return document, retort.load(raw_changes, scn.ScenarioChanges)
