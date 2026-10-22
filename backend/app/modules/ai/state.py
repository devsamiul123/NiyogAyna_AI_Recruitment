from typing import TypedDict

class AIState(TypedDict, total=False):
    job_id: str
    provider: str
    model: str
    prompt: str
    prepared_prompt: str
    result: str | None
    attempts: int
    max_attempts: int
    timeout_seconds: int
    status: str
    stage: str
    progress: int
    error_code: str | None
    error_message: str | None
    retryable: bool
    retry_after: float
