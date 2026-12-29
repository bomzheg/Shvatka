from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship

from shvatka.core.models import dto
from shvatka.infrastructure.db.models import Base
from shvatka.infrastructure.db.models.levels_times import LevelTime


class Nomination(Base):
    __tablename__ = "nominations"
    __mapper_args__ = {"eager_defaults": True}
    id: Mapped[int] = mapped_column(primary_key=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id"))
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))
    level_number: Mapped[int | None]
    """the target; null is the finish of the game"""
    level_time_id: Mapped[int] = mapped_column(ForeignKey("levels_times.id"))
    """the branch that nominated the target when it closed"""
    level_time: Mapped[LevelTime] = relationship(foreign_keys=level_time_id)
    nominated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    discharged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    opened_level_time_id: Mapped[int | None] = mapped_column(ForeignKey("levels_times.id"))

    __table_args__ = (
        Index("ix__nominations__game_id_team_id", "game_id", "team_id"),
        Index("ix__nominations__team_id", "team_id"),
        Index("ix__nominations__level_time_id", "level_time_id"),
        Index("ix__nominations__opened_level_time_id", "opened_level_time_id"),
    )

    def to_dto(self) -> dto.Nomination:
        return dto.Nomination(
            id=self.id,
            level_number=self.level_number,
            level_time_id=self.level_time_id,
            lane=self.level_time.lane,
            nominated_at=self.nominated_at,
        )
