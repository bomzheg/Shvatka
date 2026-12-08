"""add the game-wide part of a scenario: bonus keys (SHEP-0020)

Revision ID: e5a9c3d7b1f4
Revises: a7d3e9c1b5f2
Create Date: 2026-12-07 12:00:00.000000

"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "e5a9c3d7b1f4"
down_revision = "a7d3e9c1b5f2"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("games", sa.Column("game_wide", postgresql.JSONB(), nullable=True))


def downgrade():
    # an older server knows no `game_bonus` key type: show them as plain bonus keys
    op.execute("UPDATE log_keys SET type = 'effects' WHERE type = 'game_bonus'")
    op.drop_column("games", "game_wide")
