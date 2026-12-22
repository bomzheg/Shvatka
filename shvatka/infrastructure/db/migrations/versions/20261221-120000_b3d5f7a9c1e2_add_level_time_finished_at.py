"""add levels_times.finished_at (SHEP-0004)

Revision ID: b3d5f7a9c1e2
Revises: e5a9c3d7b1f4
Create Date: 2026-12-21 12:00:00.000000

"""

import sqlalchemy as sa
from alembic import op

revision = "b3d5f7a9c1e2"
down_revision = "e5a9c3d7b1f4"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "levels_times", sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True)
    )
    # a level was left when the next one was entered; the last row of a team stays open:
    # the finish, or a level it never solved
    op.execute(
        """
        UPDATE levels_times AS lt
        SET finished_at = following.start_at
        FROM (
            SELECT
                id,
                lead(start_at) OVER (
                    PARTITION BY game_id, team_id ORDER BY start_at, id
                ) AS start_at
            FROM levels_times
        ) AS following
        WHERE following.id = lt.id
        """
    )


def downgrade():
    op.drop_column("levels_times", "finished_at")
