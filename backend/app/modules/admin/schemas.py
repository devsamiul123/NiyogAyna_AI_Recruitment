from pydantic import BaseModel, ConfigDict, Field


class ProcessingLimits(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    timeout_seconds: int = Field(ge=5, le=600)
    max_attempts: int = Field(ge=1, le=5)


class ProcessingUpdate(ProcessingLimits):
    version: int = Field(ge=0)
