from datetime import datetime, timezone
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, field_validator


class InterviewCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: UUID
    candidate_id: UUID
    scheduled_at: AwareDatetime

    @field_validator("scheduled_at")
    @classmethod
    def future(cls, value):
        if value <= datetime.now(timezone.utc):
            raise ValueError("Choose a future interview time")
        return value


class InterviewRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    job_id: UUID
    candidate_id: UUID
    scheduled_at: datetime
    created_at: datetime
