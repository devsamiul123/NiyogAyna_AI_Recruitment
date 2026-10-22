from uuid import UUID
from sqlalchemy import ForeignKey, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, Record


class ReviewBatch(Record, Base):
    __tablename__ = "review_batches"
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="queued")
    settings: Mapped[dict] = mapped_column(JSON)


class ReviewItem(Record, Base):
    __tablename__ = "review_items"
    __table_args__ = (UniqueConstraint("batch_id", "interview_id"),)
    batch_id: Mapped[UUID] = mapped_column(ForeignKey("review_batches.id", ondelete="CASCADE"), index=True)
    interview_id: Mapped[UUID] = mapped_column(ForeignKey("interviews.id", ondelete="CASCADE"), index=True)
    source_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default="queued")
    run_id: Mapped[UUID | None] = mapped_column()
    error_message: Mapped[str | None] = mapped_column(String(300))
    steps: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
