from datetime import datetime
from uuid import UUID
from sqlalchemy import DateTime, ForeignKey, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, Record


class CVExtractionBatch(Record, Base):
    __tablename__ = "cv_extraction_batches"
    __table_args__ = (UniqueConstraint("job_id", "sequence"),)
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    sequence: Mapped[int] = mapped_column(Integer)
    job_version: Mapped[int] = mapped_column(Integer)
    operation: Mapped[str] = mapped_column(String(20), default="text")
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=120)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    provider: Mapped[str] = mapped_column(String(30))
    model: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(30), default="queued")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CVWorkflowRun(Record, Base):
    __tablename__ = "cv_workflow_runs"
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    source_hash: Mapped[str] = mapped_column(String(64))
    sources: Mapped[dict] = mapped_column(JSON)
    settings: Mapped[dict] = mapped_column(JSON)
    steps: Mapped[dict] = mapped_column(JSON, default=dict)
    stage: Mapped[str] = mapped_column(String(20), default="text")
    status: Mapped[str] = mapped_column(String(30), default="queued")
    error_message: Mapped[str | None] = mapped_column(String(300))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DriveSync(Record, Base):
    __tablename__ = "cv_drive_syncs"
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), unique=True)
    folder_id: Mapped[str] = mapped_column(String(200))
    form_details: Mapped[dict | None] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), default="idle")
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result: Mapped[dict | None] = mapped_column(JSON)
    error_message: Mapped[str | None] = mapped_column(String(300))


class DriveImport(Record, Base):
    __tablename__ = "cv_drive_imports"
    __table_args__ = (UniqueConstraint("job_id", "file_id"),)
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    file_id: Mapped[str] = mapped_column(String(200))
    cv_id: Mapped[UUID | None] = mapped_column(ForeignKey("application_cvs.id", ondelete="SET NULL"))


class CVExtractionItem(Record, Base):
    __tablename__ = "cv_extraction_items"
    __table_args__ = (UniqueConstraint("batch_id", "cv_id"),)
    batch_id: Mapped[UUID] = mapped_column(ForeignKey("cv_extraction_batches.id", ondelete="CASCADE"), index=True)
    cv_id: Mapped[UUID] = mapped_column(ForeignKey("application_cvs.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    stage: Mapped[str] = mapped_column(String(20), default="queued")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(String(300))


class SyntheticTranscriptBatch(Record, Base):
    __tablename__ = "synthetic_transcript_batches"
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    settings: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), default="queued")


class SyntheticTranscriptItem(Record, Base):
    __tablename__ = "synthetic_transcript_items"
    __table_args__ = (UniqueConstraint("batch_id", "cv_id", "round_number"),)
    batch_id: Mapped[UUID] = mapped_column(ForeignKey("synthetic_transcript_batches.id", ondelete="CASCADE"), index=True)
    cv_id: Mapped[UUID] = mapped_column(ForeignKey("application_cvs.id", ondelete="CASCADE"), index=True)
    round_number: Mapped[int] = mapped_column(Integer)
    scenario: Mapped[dict] = mapped_column(JSON)
    source: Mapped[dict] = mapped_column(JSON)
    source_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default="queued")
    stage: Mapped[str] = mapped_column(String(20), default="queued")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    interview_id: Mapped[UUID | None] = mapped_column(ForeignKey("interviews.id", ondelete="SET NULL"))
    error_message: Mapped[str | None] = mapped_column(String(300))
