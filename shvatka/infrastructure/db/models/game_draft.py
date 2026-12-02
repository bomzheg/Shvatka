from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from shvatka.infrastructure.db.models.base import Base


class GameDraft(Base):
    """What the author typed into the web constructor, kept as is (SHEP-0016).

    Never validated as a scenario: the levels tables are the scenario, this is
    only the form waiting to become one.
    """

    __tablename__ = "game_drafts"

    game_id: Mapped[int] = mapped_column(
        ForeignKey("games.id", ondelete="CASCADE"), primary_key=True
    )
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    base_scenario_version: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_by_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("players.id"), nullable=False
    )

    __table_args__ = (Index("ix__game_drafts__updated_by_id", "updated_by_id"),)
