from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field


class DocumentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    uploaded_by: UUID | None
    filename: str
    file_type: str
    size_bytes: int
    status: str
    progress: int
    chunk_count: int
    error_message: str | None
    created_at: datetime


class RetrievalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: str = Field(min_length=1, max_length=500)
    document_ids: list[UUID] | None = Field(default=None, max_length=50)
    limit: int = Field(default=5, ge=1, le=10)


class SourceRead(BaseModel):
    document_id: UUID
    chunk_id: UUID
    filename: str
    location: str
    position: int
    text: str
    score: float
