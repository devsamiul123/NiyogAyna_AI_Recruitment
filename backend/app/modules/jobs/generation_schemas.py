from typing import Annotated
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field
from app.modules.ai.schemas import Provider

ShortText = Annotated[str, Field(min_length=1, max_length=500)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


class SkillRequirement(StrictModel):
    name: ShortText
    required: bool


class Experience(StrictModel):
    minimum_years: int | None = Field(ge=0, le=50)
    description: ShortText


class JobDetails(StrictModel):
    location: ShortText | None
    employment_type: ShortText | None
    workplace: ShortText | None
    salary: ShortText | None


class JobSections(StrictModel):
    company_overview: str = Field(min_length=1, max_length=1200)
    company_source_ids: list[str] = Field(min_length=1, max_length=6)
    responsibilities: list[ShortText] = Field(min_length=1, max_length=10)
    skills: list[SkillRequirement] = Field(min_length=1, max_length=15)
    qualifications: list[ShortText] = Field(min_length=1, max_length=10)
    experience: Experience
    job_details: JobDetails


class JobGenerate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=200)
    requirements: str = Field(min_length=1, max_length=10000)
    provider: Provider
    model: str = Field(min_length=1, max_length=200, pattern=r"^[a-zA-Z0-9@][a-zA-Z0-9_./:@+-]*$")
    document_ids: list[UUID] | None = Field(default=None, min_length=1, max_length=50)
