from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class JobCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=10000)


class JobSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    title: str
    generation_status: str
    generation_stage: str
    generation_progress: int
    generation_error: str | None
    current_version: int
    id: UUID
    owner_id: UUID | None
    created_at: datetime


class JobRead(JobSummary):
    description: str
