"""delete the levels_times row of the finish (SHEP-0004)

Revision ID: c4e6a8b0d2f3
Revises: b3d5f7a9c1e2
Create Date: 2026-12-22 12:00:00.000000

"""

from alembic import op

revision = "c4e6a8b0d2f3"
down_revision = "b3d5f7a9c1e2"
branch_labels = None
depends_on = None

# A finished team's last row, numbered past the last level, next to the level it left at
# that moment: that one already has the moment in finished_at.
FINISH_ROWS = """
    CREATE TEMPORARY TABLE finish_rows ON COMMIT DROP AS
    SELECT ordered.id, ordered.previous_id
    FROM (
        SELECT
            id,
            game_id,
            level_number,
            lag(id) OVER team_levels AS previous_id,
            lead(id) OVER team_levels AS next_id
        FROM levels_times
        WINDOW team_levels AS (PARTITION BY game_id, team_id ORDER BY start_at, id)
    ) AS ordered
    JOIN (
        SELECT game_id, count(*) AS levels_count FROM levels GROUP BY game_id
    ) AS game_levels ON game_levels.game_id = ordered.game_id
    WHERE ordered.level_number >= game_levels.levels_count
        AND ordered.next_id IS NULL
        AND ordered.previous_id IS NOT NULL
"""


def upgrade():
    op.execute(FINISH_ROWS)
    # the crawler tied the keys of the last level to the finish
    for table in ("log_keys", "event_log", "timers_log"):
        op.execute(
            f"""
            UPDATE {table}
            SET level_time_id = finish_rows.previous_id
            FROM finish_rows
            WHERE {table}.level_time_id = finish_rows.id
            """  # noqa: S608
        )
    op.execute("DELETE FROM levels_times USING finish_rows WHERE levels_times.id = finish_rows.id")
    op.execute("DROP TABLE finish_rows")


def downgrade():
    # the row gets a new id, and what upgrade() tied to the last level stays there
    op.execute(
        """
        INSERT INTO levels_times (game_id, team_id, level_number, start_at)
        SELECT
            level_time.game_id,
            level_time.team_id,
            (SELECT count(*) FROM levels WHERE levels.game_id = level_time.game_id),
            max(level_time.finished_at)
        FROM levels_times AS level_time
        GROUP BY level_time.game_id, level_time.team_id
        HAVING bool_and(level_time.finished_at IS NOT NULL)
        """
    )
