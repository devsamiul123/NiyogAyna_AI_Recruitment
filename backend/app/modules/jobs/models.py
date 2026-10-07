from uuid import UUID
from sqlalchemy import ForeignKey, Integer, JSON, String, Text, UniqueConstraint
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


class JobVersion(Record, Base):
    __tablename__ = "job_versions"
    __table_args__ = (UniqueConstraint("job_id", "version"),)
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200))
    requirements: Mapped[str] = mapped_column(Text)
    sections: Mapped[dict] = mapped_column(JSON)
    sources: Mapped[list] = mapped_column(JSON)
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(200))
    schema_version: Mapped[int] = mapped_column(Integer, default=1)
