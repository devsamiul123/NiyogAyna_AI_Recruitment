import re
from datetime import datetime, timezone
from uuid import UUID
from urllib.parse import urlsplit
from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.core.links import interview_link
from app.shared.scheduling.limits import MAX_SCHEDULING_CANDIDATES
from app.modules.interviews.schedule.invitations.templates import validate_template


def future_time(value):
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Interview time must include a timezone")
    value = value.astimezone(timezone.utc)
    if value <= datetime.now(timezone.utc):
        raise ValueError("Choose a future interview time")
    return value


class InvitationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    score_ids: list[UUID] = Field(min_length=1, max_length=MAX_SCHEDULING_CANDIDATES)
    scheduled_at: datetime
    interval_minutes: int = Field(default=30, ge=5, le=240)
    calendar_version: int | None = Field(default=None, ge=0)
    meeting_url: str = Field(default_factory=interview_link, min_length=1, max_length=2000)
    message: str = Field(default="", max_length=2000)
    body_template: str | None = Field(default=None, max_length=6000)
    contacts_reviewed: bool = Field(strict=True)

    @field_validator("body_template")
    @classmethod
    def template(cls, value):
        return validate_template(value)

    @field_validator("scheduled_at")
    @classmethod
    def schedule(cls, value):
        return future_time(value)

    @field_validator("meeting_url")
    @classmethod
    def meeting(cls, value):
        value = value.strip()
        if re.search(r"[\x00-\x20\x7f\\]", value):
            raise ValueError("Provide a valid HTTP or HTTPS interview link")
        try:
            parsed = urlsplit(value)
            if parsed.port is not None and not 1 <= parsed.port <= 65535:
                raise ValueError()
            if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
                raise ValueError()
        except ValueError:
            raise ValueError("Provide a valid HTTP or HTTPS interview link") from None
        return value

    @field_validator("message")
    @classmethod
    def clean_message(cls, value):
        if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", value):
            raise ValueError("Message cannot contain control characters")
        return value.strip()
