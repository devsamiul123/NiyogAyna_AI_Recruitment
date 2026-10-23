from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, Field
from app.modules.auth.dependencies import CurrentUser, Database, require_admin, require_interviewer
from app.modules.scheduling.models import OfficeCalendar
from app.modules.scheduling.limits import MAX_SCHEDULING_CANDIDATES
from app.modules.scheduling.service import CalendarSettings, StrictModel, calendar_read, schedule_times

router = APIRouter(prefix="/api/v1/scheduling", tags=["Office calendar"])


@router.get("/calendar")
def read_calendar(user: CurrentUser, db: Database):
    if user.role not in {"admin", "interviewer"}:
        raise HTTPException(403, "Staff access required")
    return calendar_read(db)


class CalendarUpdate(StrictModel):
    version: int = Field(ge=0)
    settings: CalendarSettings


@router.put("/calendar", dependencies=[Depends(require_admin)])
def update_calendar(payload: CalendarUpdate, db: Database):
    current = calendar_read(db, True)
    if current["version"] != payload.version:
        raise HTTPException(409, "Office calendar changed; reload before saving")
    row = db.get(OfficeCalendar, 1)
    if not row:
        row = OfficeCalendar(id=1, version=0, settings={})
        db.add(row)
    row.settings = payload.settings.model_dump(mode="json")
    row.version += 1
    db.commit()
    return calendar_read(db)


class Preview(StrictModel):
    scheduled_at: AwareDatetime | None = None
    local_start: datetime | None = None
    count: int = Field(default=1, ge=1, le=MAX_SCHEDULING_CANDIDATES)
    interval_minutes: int = Field(default=30, ge=5, le=240)
    calendar_version: int | None = Field(default=None, ge=0)


@router.post("/preview", dependencies=[Depends(require_interviewer)])
def preview(payload: Preview, db: Database):
    calendar = calendar_read(db)
    if (payload.scheduled_at is None) == (payload.local_start is None):
        raise HTTPException(422, "Provide one starting time")
    requested = payload.scheduled_at
    if requested is None:
        if payload.local_start.tzinfo:
            raise HTTPException(422, "Local start must be an office-local time")
        requested = payload.local_start.replace(tzinfo=ZoneInfo(calendar["settings"]["timezone"]))
    if requested <= datetime.now(timezone.utc):
        raise HTTPException(422, "Choose a future interview time")
    from datetime import timedelta
    slots = schedule_times(db, requested, payload.count, payload.interval_minutes, payload.calendar_version)
    return {"version": calendar["version"], "timezone": calendar["settings"]["timezone"],
            "appointments": [{"start": value, "end": value + timedelta(minutes=payload.interval_minutes)} for value in slots]}
