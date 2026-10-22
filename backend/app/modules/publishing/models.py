from datetime import datetime
from uuid import UUID
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, Record


class JobPosting(Record, Base):
    __tablename__ = "job_postings"
    __table_args__ = (UniqueConstraint("job_id", "platform", "version"),)
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    platform: Mapped[str] = mapped_column(String(20))
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    remote_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    remote_id: Mapped[str | None] = mapped_column(String(500))
    post_url: Mapped[str | None] = mapped_column(String(2000))
    destination: Mapped[str] = mapped_column(String(500))
    service_url: Mapped[str] = mapped_column(String(500))
    application_url: Mapped[str] = mapped_column(String(500))
    google_form_url: Mapped[str | None] = mapped_column(String(500))
    input_title: Mapped[str | None] = mapped_column(String(200))
    input_body: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(String(300))
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PostingCleanup(Record, Base):
    __tablename__ = "posting_cleanup"
    platform: Mapped[str] = mapped_column(String(20))
    destination: Mapped[str] = mapped_column(String(500))
    service_url: Mapped[str] = mapped_column(String(500))
    posting_key: Mapped[str] = mapped_column(String(40), unique=True)
    error_message: Mapped[str | None] = mapped_column(String(300))
