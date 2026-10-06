from uuid import UUID
from pydantic import BaseModel, ConfigDict

class JobOwnerUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    owner_id: UUID | None

class CandidateAccountUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: UUID | None
