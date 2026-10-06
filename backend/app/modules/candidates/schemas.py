from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class CandidateCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    job_id: UUID
    user_id: UUID | None = None
    full_name: str = Field(min_length=1, max_length=200)
    email: EmailStr = Field(max_length=254)


class CandidateRead(CandidateCreate):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    created_at: datetime
