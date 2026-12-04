import pytest

from shvatka.core.models import dto
from shvatka.core.models.dto import action, hints, scn
from shvatka.core.models.enums import GameStatus
from shvatka.core.rules.level import check_can_link_to_game
from shvatka.core.utils import exceptions


def create_level_scn(id_: str) -> scn.LevelScenario:
    return scn.LevelScenario(
        id=id_,
        time_hints=scn.HintsList(
            [
                hints.TimeHint(time=0, hint=[hints.TextHint(text="hint")]),
                hints.TimeHint(time=5, hint=[hints.TextHint(text="other hint")]),
            ]
        ),
        conditions=scn.Conditions([action.KeyWinCondition({"SH123"})]),
        __model_version__=1,
    )


def create_author() -> dto.Player:
    return dto.Player(id=1, can_be_author=True, is_dummy=False, username="author")


def create_game() -> dto.Game:
    return dto.Game(
        id=10,
        author=create_author(),
        name="game",
        status=GameStatus.underconstruction,
        manage_token="",
        start_at=None,
        number=None,
        results=dto.GameResults(
            published_chanel_id=None, results_picture_file_id=None, keys_url=None
        ),
    )


def create_level(db_id: int, name_id: str, game_id: int | None = None) -> dto.Level:
    return dto.Level(
        db_id=db_id,
        name_id=name_id,
        author=create_author(),
        scenario=create_level_scn(name_id),
        game_id=game_id,
        number_in_game=None if game_id is None else 0,
    )


def test_game_scenario_rejects_duplicate_level_ids():
    with pytest.raises(exceptions.GameError, match="final"):
        scn.GameScenario(
            name="game",
            levels=[create_level_scn("final"), create_level_scn("x"), create_level_scn("final")],
            __model_version__=1,
        )


def test_game_scenario_accepts_unique_level_ids():
    game = scn.GameScenario(
        name="game",
        levels=[create_level_scn("start"), create_level_scn("final")],
        __model_version__=1,
    )
    assert [level.id for level in game.levels] == ["start", "final"]


def test_link_refuses_name_already_in_game():
    game = create_game()
    with pytest.raises(exceptions.LevelNameTaken):
        check_can_link_to_game(
            game, create_level(2, "final"), [create_level(1, "final", game_id=game.id)]
        )


def test_link_allows_other_names():
    game = create_game()
    check_can_link_to_game(
        game, create_level(2, "final"), [create_level(1, "start", game_id=game.id)]
    )


def test_link_ignores_the_level_itself():
    game = create_game()
    level = create_level(1, "final", game_id=game.id)
    check_can_link_to_game(game, level, [level])


def test_link_refuses_level_of_another_game():
    with pytest.raises(exceptions.SHDataBreach):
        check_can_link_to_game(create_game(), create_level(2, "final", game_id=99), [])
