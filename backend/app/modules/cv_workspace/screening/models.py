from datetime import datetime
from uuid import UUID
from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, Float, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, Record

VECTOR_DIMENSIONS = 768


class CVVectorDocument(Record, Base):
    __tablename__ = "cv_vector_documents"
    cv_id: Mapped[UUID] = mapped_column(ForeignKey("application_cvs.id", ondelete="CASCADE"), unique=True)
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    cv_revision: Mapped[int] = mapped_column(Integer)
    model_signature: Mapped[str] = mapped_column(String(64))


class CVVectorChunk(Record, Base):
    __tablename__ = "cv_vector_chunks"
    document_id: Mapped[UUID] = mapped_column(ForeignKey("cv_vector_documents.id", ondelete="CASCADE"), index=True)
    location: Mapped[str] = mapped_column(String(150))
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list] = mapped_column(Vector(VECTOR_DIMENSIONS).with_variant(JSON(), "sqlite"))


class SemanticSearch(Record, Base):
    __tablename__ = "semantic_searches"
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    job_version: Mapped[int] = mapped_column(Integer)
    embedding_model: Mapped[str] = mapped_column(String(200))
    model_signature: Mapped[str | None] = mapped_column(String(64))
    requirements: Mapped[list] = mapped_column(JSON)
    query_vectors: Mapped[list | None] = mapped_column(JSON)
    focus: Mapped[str] = mapped_column(String(1000), default="")
    match_threshold: Mapped[float] = mapped_column(Float)
    close_threshold: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(30), default="queued")
    stage: Mapped[str] = mapped_column(String(30), default="queued")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(String(300))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SemanticMatch(Record, Base):
    __tablename__ = "semantic_matches"
    __table_args__ = (UniqueConstraint("search_id", "cv_id"),)
    search_id: Mapped[UUID] = mapped_column(ForeignKey("semantic_searches.id", ondelete="CASCADE"), index=True)
    cv_id: Mapped[UUID] = mapped_column(ForeignKey("application_cvs.id", ondelete="CASCADE"), index=True)
    cv_revision: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    label: Mapped[str | None] = mapped_column(String(20))
    similarity: Mapped[float | None] = mapped_column(Float)
    coverage: Mapped[list | None] = mapped_column(JSON)
    error_message: Mapped[str | None] = mapped_column(String(300))


class ScoringBatch(Record, Base):
    __tablename__ = "cv_scoring_batches"
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    search_id: Mapped[UUID] = mapped_column(ForeignKey("semantic_searches.id", ondelete="CASCADE"))
    job_version: Mapped[int] = mapped_column(Integer)
    job_snapshot: Mapped[dict] = mapped_column(JSON)
    weights: Mapped[dict] = mapped_column(JSON)
    provider: Mapped[str] = mapped_column(String(30))
    model: Mapped[str] = mapped_column(String(200))
    timeout_seconds: Mapped[int] = mapped_column(Integer)
    max_attempts: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(30), default="queued")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ScoringItem(Record, Base):
    __tablename__ = "cv_scoring_items"
    __table_args__ = (UniqueConstraint("batch_id", "cv_id"),)
    batch_id: Mapped[UUID] = mapped_column(ForeignKey("cv_scoring_batches.id", ondelete="CASCADE"), index=True)
    cv_id: Mapped[UUID] = mapped_column(ForeignKey("application_cvs.id", ondelete="CASCADE"), index=True)
    cv_revision: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    stage: Mapped[str] = mapped_column(String(30), default="queued")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    match_snapshot: Mapped[dict] = mapped_column(JSON)
    result: Mapped[dict | None] = mapped_column(JSON)
    error_message: Mapped[str | None] = mapped_column(String(300))
