"""add game drafts and games.scenario_version

Revision ID: f2b4d6e8a0c1
Revises: c8f1a2b3d4e5
Create Date: 2026-12-02 12:00:00.000000

"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "f2b4d6e8a0c1"
down_revision = "c8f1a2b3d4e5"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "games",
        sa.Column("scenario_version", sa.Integer(), server_default="1", nullable=False),
    )
    op.create_table(
        "game_drafts",
        sa.Column("game_id", sa.Integer(), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("base_scenario_version", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by_id", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["game_id"],
            ["games.id"],
            name=op.f("game_drafts_game_id_fkey"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by_id"], ["players.id"], name=op.f("game_drafts_updated_by_id_fkey")
        ),
        sa.PrimaryKeyConstraint("game_id", name=op.f("game_drafts_pkey")),
    )
    op.create_index(
        "ix__game_drafts__updated_by_id", "game_drafts", ["updated_by_id"], unique=False
    )


def downgrade():
    op.drop_index("ix__game_drafts__updated_by_id", table_name="game_drafts")
    op.drop_table("game_drafts")
    op.drop_column("games", "scenario_version")
