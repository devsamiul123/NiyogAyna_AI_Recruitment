from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.ai.schemas import Provider


class ExtractionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: Provider | None = None
    model: str | None = Field(default=None, min_length=1, max_length=200)
    cv_ids: list[UUID] | None = Field(default=None, min_length=1, max_length=100)
    retry_failed: bool = False


class DriveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    folder: str | None = Field(default=None, min_length=1, max_length=500)
