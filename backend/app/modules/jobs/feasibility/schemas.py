import re
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator
from app.shared.ai.schemas import Provider
from app.modules.cv_workspace.screening.privacy import SENSITIVE

EvidenceState = Literal["supported", "not_supported", "unknown"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Criterion(StrictModel):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,48}$")
    label: str = Field(min_length=3, max_length=200)
    source_text: str = Field(min_length=3, max_length=1000)
    kind: Literal["skill", "experience", "qualification"] = "skill"
    required: bool = True
    locked: bool = False
    minimum_years: float | None = Field(default=None, ge=0, le=60, allow_inf_nan=False)

    @model_validator(mode="after")
    def valid_criterion(self):
        if SENSITIVE.search(self.label + " " + self.source_text) or re.search(r"\b(age|national origin|citizenship|native speaker)\b", self.label + " " + self.source_text, re.I):
            raise ValueError("Use job-related skills and qualifications, excluding protected personal characteristics")
        if self.locked and not self.required:
            raise ValueError("A locked essential requirement must be mandatory")
        if self.kind == "experience" and self.minimum_years is None:
            raise ValueError("Experience requirements need an explicit minimum number of years")
        if self.kind != "experience" and self.minimum_years is not None:
            raise ValueError("Only experience requirements have a numeric threshold")
        return self


class ConfigurationInput(StrictModel):
    base_version: int = Field(ge=1)
    revision: int = Field(ge=0)
    criteria: list[Criterion] = Field(min_length=1, max_length=10)

    @model_validator(mode="after")
    def unique_criteria(self):
        if len({row.id for row in self.criteria}) != len(self.criteria):
            raise ValueError("Requirement identifiers must be unique")
        if not any(row.required for row in self.criteria):
            raise ValueError("Keep at least one mandatory requirement")
        return self


class RequirementDraftRequest(StrictModel):
    provider: Provider
    model: str = Field(min_length=1, max_length=200)
    base_version: int = Field(ge=1)
    revision: int = Field(ge=0)


class DraftCriterion(StrictModel):
    label: str = Field(min_length=3, max_length=200)
    source_text: str = Field(min_length=3, max_length=1000)
    kind: Literal["skill", "experience", "qualification"] = "skill"
    required: bool = True
    minimum_years: float | None = Field(default=None, ge=0, le=60, allow_inf_nan=False)


class RequirementDraftOutput(StrictModel):
    criteria: list[DraftCriterion] = Field(default_factory=list, max_length=10)


class EvidenceRequest(StrictModel):
    provider: Provider
    model: str = Field(min_length=1, max_length=200)
    retry_failed: bool = False


class EvidenceCell(StrictModel):
    criterion_id: str = Field(max_length=48)
    state: EvidenceState = "unknown"
    location: str | None = Field(default=None, max_length=150)
    quote: str | None = Field(default=None, max_length=1500)
    observed_years: float | None = Field(default=None, ge=0, le=60, allow_inf_nan=False)
    reason: str = Field(default="Insufficient explicit evidence", max_length=600)


class EvidenceOutput(StrictModel):
    cells: list[EvidenceCell] = Field(max_length=10)


class EvidenceCorrection(EvidenceCell):
    source_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    snapshot_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class RequirementChange(StrictModel):
    criterion_id: str = Field(min_length=1, max_length=48)
    action: Literal["make_desirable", "lower_experience"]
    minimum_years: float | None = Field(default=None, ge=0, le=60, allow_inf_nan=False)


class AdvisorRequest(StrictModel):
    changes: list[RequirementChange] = Field(default_factory=list, max_length=10)
    snapshot_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class EvidenceInspection(StrictModel):
    criterion_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,48}$")
    snapshot_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    offset: int = Field(default=0, ge=0, le=1000)
    limit: int = Field(default=10, ge=1, le=10)


class ToolSnapshot(StrictModel):
    job_id: UUID
    snapshot_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
