from datetime import datetime
from uuid import UUID
from sqlalchemy import DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record


class Job(Record, Base):
    __tablename__ = "jobs"
    owner_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)

    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    requirements: Mapped[str | None] = mapped_column(Text)
    document_ids: Mapped[list | None] = mapped_column(JSON)
    generation_status: Mapped[str] = mapped_column(String(20), default="manual")
    generation_stage: Mapped[str] = mapped_column(String(30), default="complete")
    generation_progress: Mapped[int] = mapped_column(Integer, default=100)
    generation_error: Mapped[str | None] = mapped_column(String(300))
    current_version: Mapped[int] = mapped_column(Integer, default=0)
    score_weights: Mapped[dict | None] = mapped_column(JSON)
    approved_version: Mapped[int | None] = mapped_column(Integer)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    jd_details: Mapped[dict | None] = mapped_column(JSON)
    intake_status: Mapped[str] = mapped_column(String(20), default="draft", server_default="draft")
    google_form_url: Mapped[str | None] = mapped_column(String(500))
    application_base_url: Mapped[str | None] = mapped_column(String(200))


class JobVersion(Record, Base):
    __tablename__ = "job_versions"
    __table_args__ = (UniqueConstraint("job_id", "version"),)
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200))
    requirements: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, default="")
    prompt: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(20), default="generation")
    status: Mapped[str] = mapped_column(String(20), default="accepted")
    base_version: Mapped[int | None] = mapped_column(Integer)
    ai_job_id: Mapped[UUID | None] = mapped_column(ForeignKey("ai_jobs.id", ondelete="SET NULL"), index=True)
    score_weights: Mapped[dict | None] = mapped_column(JSON)
    sections: Mapped[dict | None] = mapped_column(JSON)
    missing_information: Mapped[list | None] = mapped_column(JSON)
    sources: Mapped[list] = mapped_column(JSON)
    provider: Mapped[str | None] = mapped_column(String(20))
    model: Mapped[str | None] = mapped_column(String(200))
    schema_version: Mapped[int] = mapped_column(Integer, default=1)


class JobManualUpdate(Record, Base):
    __tablename__ = "job_manual_updates"
    __table_args__ = (UniqueConstraint("job_id", "version"),)
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    base_version: Mapped[int] = mapped_column(Integer)
    message: Mapped[str] = mapped_column(String(40), default="Manual update")
