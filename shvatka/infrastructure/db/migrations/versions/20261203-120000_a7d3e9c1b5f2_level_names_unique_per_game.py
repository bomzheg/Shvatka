"""level name_id unique per game, not per author (SHEP-0017)

Revision ID: a7d3e9c1b5f2
Revises: f2b4d6e8a0c1
Create Date: 2026-12-03 12:00:00.000000

"""

from alembic import op

revision = "a7d3e9c1b5f2"
down_revision = "f2b4d6e8a0c1"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint("uq__levels__author_id", "levels", type_="unique")
    op.create_unique_constraint("uq__levels__game_id", "levels", ["game_id", "name_id"])
    op.create_index("ix__levels__author_id", "levels", ["author_id"], unique=False)


def downgrade():
    # fails once an author has two levels with the same name_id; that is accepted
    op.drop_index("ix__levels__author_id", table_name="levels")
    op.drop_constraint("uq__levels__game_id", "levels", type_="unique")
    op.create_unique_constraint("uq__levels__author_id", "levels", ["author_id", "name_id"])
