from datetime import datetime
from uuid import UUID
from sqlalchemy import DateTime, ForeignKey, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, Record


class JobApplication(Record, Base):
    __tablename__ = "job_applications"
    __table_args__ = (UniqueConstraint("job_id", "user_id"),)
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    candidate_id: Mapped[UUID] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"), unique=True)
    job_version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="awaiting_cv")
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ApplicationCV(Record, Base):
    __tablename__ = "application_cvs"
    __table_args__ = (UniqueConstraint("job_id", "import_hash"),)
    application_id: Mapped[UUID | None] = mapped_column(ForeignKey("job_applications.id", ondelete="CASCADE"), unique=True)
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    file_type: Mapped[str] = mapped_column(String(10), default="pdf")
    source: Mapped[str] = mapped_column(String(20), default="candidate")
    uploaded_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    content_hash: Mapped[str | None] = mapped_column(String(64))
    import_hash: Mapped[str | None] = mapped_column(String(64))
    screening_revision: Mapped[int] = mapped_column(Integer, default=0)
    screening_contact: Mapped[dict | None] = mapped_column(JSON)
    text_status: Mapped[str] = mapped_column(String(20), default="stored")
    analysis_status: Mapped[str] = mapped_column(String(20), default="pending")
    synthetic_details: Mapped[dict | None] = mapped_column(JSON)
    profile: Mapped[dict | None] = mapped_column(JSON)
    stage: Mapped[str] = mapped_column(String(20), default="stored")
    filename: Mapped[str] = mapped_column(String(180))
    size_bytes: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="stored")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(String(300))
    sections: Mapped[list | None] = mapped_column(JSON)


class CVFileCleanup(Record, Base):
    __tablename__ = "cv_file_cleanup"
    file_id: Mapped[UUID] = mapped_column(unique=True)
