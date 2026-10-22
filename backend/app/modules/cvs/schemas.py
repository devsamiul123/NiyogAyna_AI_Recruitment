from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.ai.schemas import Provider


class ExtractionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: Provider | None = None
    model: str | None = Field(default=None, min_length=1, max_length=200)
    timeout_seconds: int = Field(default=120, ge=5, le=600, strict=True)
    max_attempts: int = Field(default=3, ge=1, le=5, strict=True)
    cv_ids: list[UUID] | None = Field(default=None, min_length=1, max_length=100)
    retry_failed: bool = False


class DriveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    folder: str | None = Field(default=None, min_length=1, max_length=500)
