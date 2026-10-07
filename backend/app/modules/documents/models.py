from uuid import UUID
from sqlalchemy import ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, Record

COMPANY_SCOPE = "company"


class CompanyDocument(Record, Base):
    __tablename__ = "company_documents"
    scope: Mapped[str] = mapped_column(String(60), default=COMPANY_SCOPE, index=True)
    uploaded_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    filename: Mapped[str] = mapped_column(String(180))
    file_type: Mapped[str] = mapped_column(String(10))
    size_bytes: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(String(200))


class DocumentChunk(Record, Base):
    __tablename__ = "document_chunks"
    __table_args__ = (UniqueConstraint("document_id", "position"),)
    document_id: Mapped[UUID] = mapped_column(ForeignKey("company_documents.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    location: Mapped[str] = mapped_column(String(60))
    text: Mapped[str] = mapped_column(Text)
    terms: Mapped[dict] = mapped_column(JSON)
