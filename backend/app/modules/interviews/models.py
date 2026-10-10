from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record


class Interview(Record, Base):
    __tablename__ = "interviews"
    __table_args__ = (
        ForeignKeyConstraint(["candidate_id", "job_id"], ["candidates.id", "candidates.job_id"], name="fk_interviews_candidate_job"),
        Index("ix_interviews_candidate_id_job_id", "candidate_id", "job_id"),
    )

    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id"), index=True)
    candidate_id: Mapped[UUID] = mapped_column()
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    candidate_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    cv_id: Mapped[UUID | None] = mapped_column(ForeignKey("application_cvs.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(20), default="scheduled", server_default="scheduled")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    interviewer_joined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    candidate_joined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
