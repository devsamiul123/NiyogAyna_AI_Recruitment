from sqlalchemy import CheckConstraint, Integer
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base


class ProcessingSettings(Base):
    __tablename__ = "processing_settings"
    __table_args__ = (
        CheckConstraint("id = 1", name="singleton"),
        CheckConstraint("timeout_seconds BETWEEN 5 AND 600", name="timeout_range"),
        CheckConstraint("max_attempts BETWEEN 1 AND 5", name="attempts_range"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version: Mapped[int] = mapped_column(Integer)
    timeout_seconds: Mapped[int] = mapped_column(Integer)
    max_attempts: Mapped[int] = mapped_column(Integer)
