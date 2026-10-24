from datetime import datetime
from uuid import UUID
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, Record


class InterviewInvitation(Record, Base):
    __tablename__ = "interview_invitations"
    __table_args__ = (UniqueConstraint("interview_id"),)
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    cv_id: Mapped[UUID] = mapped_column(ForeignKey("application_cvs.id", ondelete="CASCADE"), index=True)
    score_id: Mapped[UUID] = mapped_column(ForeignKey("cv_scoring_items.id", ondelete="CASCADE"))
    interview_id: Mapped[UUID | None] = mapped_column(ForeignKey("interviews.id", ondelete="CASCADE"), index=True)
    job_version: Mapped[int] = mapped_column(Integer)
    cv_revision: Mapped[int] = mapped_column(Integer)
    recipient: Mapped[str] = mapped_column(String(320))
    candidate_name: Mapped[str] = mapped_column(String(200))
    job_title: Mapped[str] = mapped_column(String(200))
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    meeting_url: Mapped[str] = mapped_column(String(2000))
    message: Mapped[str] = mapped_column(Text)
    body_template: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(String(300))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
