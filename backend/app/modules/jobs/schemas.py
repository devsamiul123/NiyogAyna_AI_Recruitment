from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from app.modules.ai.schemas import Provider


class JobCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=30000)


class JobUpdate(JobCreate):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid", strict=True)
    base_version: int | None = Field(default=None, ge=0)


class VersionAction(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    base_version: int = Field(ge=0)


class JobRevise(VersionAction):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    prompt: str = Field(min_length=1, max_length=10000)
    provider: Provider
    model: str = Field(min_length=1, max_length=200, pattern=r"^[a-zA-Z0-9@][a-zA-Z0-9_./:@+-]*$")


class ScoreWeights(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    technical_skills: int = Field(ge=0, le=100)
    relevant_experience: int = Field(ge=0, le=100)
    qualifications: int = Field(ge=0, le=100)

    @model_validator(mode="after")
    def total(self):
        if sum(self.model_dump().values()) != 100:
            raise ValueError("Score weights must total 100 percent")
        return self


class WeightsUpdate(VersionAction):
    score_weights: ScoreWeights


class JobSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    title: str
    generation_status: str
    generation_stage: str
    generation_progress: int
    generation_error: str | None
    current_version: int
    score_weights: dict | None
    approved_version: int | None
    approved_at: datetime | None
    id: UUID
    owner_id: UUID | None
    created_at: datetime
    intake_status: str


class JobRead(JobSummary):
    description: str
