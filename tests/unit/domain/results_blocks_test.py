import dataclasses
from datetime import timedelta
from uuid import uuid4

import pytest

from shvatka.common.data_examples import GAME_START_EXAMPLE, game_example
from shvatka.core.games.dto import BonusEvent, BonusSource
from shvatka.core.games.results import (
    BONUSES_TITLE,
    CHRONOLOGY_TITLE,
    GAME_BONUS_TITLE,
    LABEL_COLUMN,
    LEVEL_DURATIONS_TITLE,
    LEVEL_TIMES_TITLE,
    TOTAL_TITLE,
    build_results_table,
    to_results,
)
from shvatka.core.interfaces.printer import CellAddress, CellStyle, Table, TableBlock
from shvatka.core.models import dto, enums
from shvatka.core.models.dto import action
from shvatka.core.utils.exceptions import GameNotFinished

WINNER = dto.Team(id=1, name="Gryffindor", captain=None, is_dummy=False, description=None)
SECOND = dto.Team(id=2, name="Slytherin", captain=None, is_dummy=False, description=None)
LOSER = dto.Team(id=3, name="Hufflepuff", captain=None, is_dummy=False, description=None)


@pytest.fixture
def game_stat() -> dto.GameStat:
    return dto.GameStat(
        level_times={
            LOSER: _level_times(LOSER, {0: 0, 1: 40, 2: 80}),
            SECOND: _level_times(SECOND, {0: 0, 1: 20, 2: 70, 3: 100, 4: 130}),
            WINNER: _level_times(WINNER, {0: 0, 1: 30, 2: 60, 3: 90, 4: 120}),
        }
    )


def _level_times(team: dto.Team, offsets: dict[int, int]) -> list[dto.LevelTime]:
    starts = [GAME_START_EXAMPLE + timedelta(minutes=offset) for offset in offsets.values()]
    return [
        dto.LevelTime(
            id=team.id * 100 + level_number,
            game=game_example,
            team=team,
            level_number=level_number,
            start_at=start_at,
            finished_at=finished_at,
        )
        for level_number, start_at, finished_at in zip(
            offsets, starts, [*starts[1:], None], strict=True
        )
    ]


def test_teams_are_ordered_by_result(game_stat: dto.GameStat) -> None:
    table = build_results_table(game_example, game_stat)
    times = next(block for block in table.blocks if block.caption == LEVEL_TIMES_TITLE)

    assert _teams_of(table, times) == ["Gryffindor", "Slytherin", "Hufflepuff"]


def test_level_closed_by_the_end_of_the_game_has_no_duration() -> None:
    *solved, unsolved = _level_times(LOSER, {0: 0, 1: 40, 2: 80})
    unsolved.finished_at = GAME_START_EXAMPLE + timedelta(minutes=130)

    (team_levels,) = to_results(dto.GameStat(level_times={LOSER: [*solved, unsolved]})).data

    assert {
        level: [ltd.td for ltd in ltds] for level, ltds in team_levels.levels_timedelta.items()
    } == {0: [timedelta(minutes=40)], 1: [timedelta(minutes=40)]}


def test_every_block_of_the_table_is_reported(game_stat: dto.GameStat) -> None:
    table = build_results_table(game_example, game_stat)

    assert [block.caption for block in table.blocks] == [
        LEVEL_TIMES_TITLE,
        LEVEL_DURATIONS_TITLE,
        CHRONOLOGY_TITLE,
    ]


def test_blocks_do_not_overlap(game_stat: dto.GameStat) -> None:
    table = build_results_table(game_example, game_stat)

    for previous, block in zip(table.blocks[:-1], table.blocks[1:], strict=False):
        assert previous.last_row < block.first_row


def test_a_block_covers_its_own_rows(game_stat: dto.GameStat) -> None:
    table = build_results_table(game_example, game_stat)
    times = next(block for block in table.blocks if block.caption == LEVEL_TIMES_TITLE)

    caption = table.fields[CellAddress(row=times.first_row, column=LABEL_COLUMN)]
    assert caption.value == LEVEL_TIMES_TITLE
    assert caption.style is CellStyle.SECTION
    assert _teams_of(table, times) == ["Gryffindor", "Slytherin", "Hufflepuff"]


def test_bonuses_become_a_block_of_their_own(game_stat: dto.GameStat) -> None:
    bonus = BonusEvent(
        at=GAME_START_EXAMPLE + timedelta(minutes=35),
        effects=action.Effects(id=uuid4(), bonus_minutes=5),
        source=BonusSource.key,
        key="SHБОНУС",
        level_time_id=WINNER.id * 100 + 1,
    )

    table = build_results_table(game_example, game_stat, bonuses={WINNER.id: [bonus]})

    assert BONUSES_TITLE in [block.caption for block in table.blocks]


def _bonus(minutes: float, level_time_id: int, source: BonusSource, key: str) -> BonusEvent:
    return BonusEvent(
        at=GAME_START_EXAMPLE + timedelta(minutes=35),
        effects=action.Effects(id=uuid4(), bonus_minutes=minutes),
        source=source,
        key=key,
        level_time_id=level_time_id,
    )


def _column_of(table: Table, title: str) -> int:
    (column,) = (a.column for a, c in table.fields.items() if c.value == title)
    return column


def _row_of(table: Table, team: dto.Team, after_row: int) -> int:
    return min(
        a.row
        for a, c in table.fields.items()
        if c.value == team.name and a.column == LABEL_COLUMN and a.row > after_row
    )


def test_game_bonus_gets_a_column_of_its_own(game_stat: dto.GameStat) -> None:
    level_bonus = _bonus(5, WINNER.id * 100 + 1, BonusSource.key, "SHБОНУС")
    game_bonus = _bonus(3, WINNER.id * 100 + 1, BonusSource.game_key, "SHGAME")

    table = build_results_table(
        game_example, game_stat, bonuses={WINNER.id: [level_bonus, game_bonus]}
    )

    game_column = _column_of(table, GAME_BONUS_TITLE)
    total_column = _column_of(table, TOTAL_TITLE)
    assert total_column == game_column + 1
    (block,) = (b for b in table.blocks if b.caption == BONUSES_TITLE)
    winner_row = _row_of(table, WINNER, after_row=block.first_row)
    level_column = game_column - len(game_example.levels) + 1
    assert table.fields[CellAddress(row=winner_row, column=level_column)].value == 5
    assert table.fields[CellAddress(row=winner_row, column=game_column)].value == 3
    assert table.fields[CellAddress(row=winner_row, column=total_column)].value == 8
    second_row = _row_of(table, SECOND, after_row=block.first_row)
    assert table.fields[CellAddress(row=second_row, column=game_column)].value is None


def test_no_game_bonus_column_without_game_bonuses(game_stat: dto.GameStat) -> None:
    level_bonus = _bonus(5, WINNER.id * 100 + 1, BonusSource.key, "SHБОНУС")

    table = build_results_table(game_example, game_stat, bonuses={WINNER.id: [level_bonus]})

    assert GAME_BONUS_TITLE not in [c.value for c in table.fields.values()]


def test_of_unfinished_game(game_stat: dto.GameStat) -> None:
    started = dataclasses.replace(game_example, status=enums.GameStatus.started)

    with pytest.raises(GameNotFinished):
        build_results_table(started, game_stat)


def _teams_of(table: Table, block: TableBlock) -> list[str]:
    return [
        str(cell.value)
        for row in range(block.first_row, block.last_row + 1)
        if (cell := table.fields.get(CellAddress(row=row, column=LABEL_COLUMN)))
        and cell.style is CellStyle.TEAM
    ]
