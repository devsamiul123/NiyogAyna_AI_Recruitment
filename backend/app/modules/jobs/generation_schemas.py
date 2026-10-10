from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field
from app.modules.ai.schemas import Provider


class JobGenerate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=200)
    requirements: str = Field(min_length=1, max_length=10000)
    provider: Provider
    model: str = Field(min_length=1, max_length=200, pattern=r"^[a-zA-Z0-9@][a-zA-Z0-9_./:@+-]*$")
    document_ids: list[UUID] | None = Field(default=None, min_length=1, max_length=50)
