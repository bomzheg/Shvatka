"""add levels_times.lane and nominations (SHEP-0004)

Revision ID: d7f1b3a5c9e4
Revises: c4e6a8b0d2f3
Create Date: 2026-12-24 12:00:00.000000

"""

import sqlalchemy as sa
from alembic import op

revision = "d7f1b3a5c9e4"
down_revision = "c4e6a8b0d2f3"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "levels_times", sa.Column("lane", sa.Integer(), server_default="0", nullable=False)
    )
    op.create_table(
        "nominations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("game_id", sa.Integer(), nullable=False),
        sa.Column("team_id", sa.Integer(), nullable=False),
        sa.Column("level_number", sa.Integer(), nullable=True),
        sa.Column("level_time_id", sa.Integer(), nullable=False),
        sa.Column("nominated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("discharged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("opened_level_time_id", sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk__nominations")),
        sa.ForeignKeyConstraint(["game_id"], ["games.id"], name=op.f("nominations_game_id_fkey")),
        sa.ForeignKeyConstraint(["team_id"], ["teams.id"], name=op.f("nominations_team_id_fkey")),
        sa.ForeignKeyConstraint(
            ["level_time_id"],
            ["levels_times.id"],
            name=op.f("nominations_level_time_id_fkey"),
        ),
        sa.ForeignKeyConstraint(
            ["opened_level_time_id"],
            ["levels_times.id"],
            name=op.f("nominations_opened_level_time_id_fkey"),
        ),
    )
    op.create_index("ix__nominations__game_id_team_id", "nominations", ["game_id", "team_id"])
    op.create_index("ix__nominations__team_id", "nominations", ["team_id"])
    op.create_index("ix__nominations__level_time_id", "nominations", ["level_time_id"])
    op.create_index(
        "ix__nominations__opened_level_time_id", "nominations", ["opened_level_time_id"]
    )


def downgrade():
    op.drop_table("nominations")
    op.drop_column("levels_times", "lane")
