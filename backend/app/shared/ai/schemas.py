from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field

Provider = Literal["ollama", "gemini", "mistral", "groq", "openrouter", "cloudflare"]

class AIJobCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    provider: Provider
    model: str = Field(min_length=1, max_length=200, pattern=r"^[a-zA-Z0-9@][a-zA-Z0-9_./:@+-]*$")
    prompt: str = Field(min_length=1, max_length=20000)

class AIJobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    provider: Provider
    model: str
    workflow: str
    base_version: int | None
    target_job_id: UUID | None
    output_chars: int
    status: str
    stage: str
    progress: int
    attempts: int
    max_attempts: int
    result: str | None
    error_code: str | None
    error_message: str | None
    next_retry_at: datetime | None
    created_at: datetime
    updated_at: datetime

class AIEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    job_id: UUID
    status: str
    stage: str
    progress: int
    attempt: int
    message: str
    error_code: str | None = None
    error_message: str | None = None
    output_chars: int = 0
    sequence: int | None = None
    created_at: datetime
