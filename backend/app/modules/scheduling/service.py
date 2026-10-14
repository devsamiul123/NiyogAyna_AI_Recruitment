from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from typing import Literal
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from app.modules.scheduling.models import OfficeCalendar


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Break(StrictModel):
    start: time
    end: time
    label: str = Field(default="Break", min_length=1, max_length=80)


class OfficeHours(StrictModel):
    closed: bool = False
    start: time = time(9)
    end: time = time(18)
    breaks: list[Break] | None = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def valid(self):
        values = [self.start, self.end, *[value for pause in self.breaks or [] for value in (pause.start, pause.end)]]
        if any(value.tzinfo or value.second or value.microsecond for value in values):
            raise ValueError("Use local office times with minute precision")
        if self.start >= self.end:
            raise ValueError("Office closing must follow opening on the same day")
        if self.closed:
            return self
        previous = self.start
        for pause in sorted(self.breaks or [], key=lambda value: value.start):
            if not previous <= pause.start < pause.end <= self.end:
                raise ValueError("Breaks must fit office hours and cannot overlap")
            previous = pause.end
        return self


class Day(OfficeHours):
    weekday: int = Field(ge=0, le=6)


class WeekdayOverride(Day):
    breaks: list[Break] | None = Field(default=None, max_length=10)


class DateOverride(OfficeHours):
    date: date
    breaks: list[Break] | None = Field(default=None, max_length=10)


class Holiday(StrictModel):
    date: date
    label: str = Field(min_length=1, max_length=100)


class CalendarSettings(StrictModel):
    enabled: bool = False
    timezone: Literal["Asia/Dhaka", "UTC"] = "Asia/Dhaka"
    range_start: date | None = None
    range_end: date | None = None
    week: list[Day] = Field(default_factory=list, max_length=7)
    common: OfficeHours | None = None
    weekly_holidays: list[int] = Field(default_factory=list, max_length=7)
    weekday_overrides: list[WeekdayOverride] = Field(default_factory=list, max_length=7)
    date_overrides: list[DateOverride] = Field(default_factory=list, max_length=730)
    holidays: list[Holiday] = Field(default_factory=list, max_length=730)

    @model_validator(mode="after")
    def valid(self):
        if len(set(self.weekly_holidays)) != len(self.weekly_holidays) or any(day not in range(7) for day in self.weekly_holidays):
            raise ValueError("Choose unique weekly holiday weekdays")
        if len({row.weekday for row in self.weekday_overrides}) != len(self.weekday_overrides):
            raise ValueError("Use one override per weekday")
        if len({row.date for row in self.date_overrides}) != len(self.date_overrides):
            raise ValueError("Use one override per date")
        if self.common:
            if self.common.closed:
                raise ValueError("Common office hours must describe a working day")
            overrides = {row.weekday: row for row in self.weekday_overrides}
            self.week = [effective_day(overrides.get(day) or self.common, self.common, day,
                day in self.weekly_holidays and day not in overrides) for day in range(7)]
        else:
            for day in self.week:
                day.breaks = day.breaks or []
        if not self.enabled:
            return self
        if not self.range_start or not self.range_end or not 0 <= (self.range_end - self.range_start).days <= 730:
            raise ValueError("Choose a maintained date range of at most two years")
        if {row.weekday for row in self.week} != set(range(7)) or not (any(not row.closed for row in self.week) or any(not row.closed for row in self.date_overrides)):
            raise ValueError("Define all seven weekdays, including at least one working day")
        if len({row.date for row in self.holidays}) != len(self.holidays):
            raise ValueError("Holiday dates must be unique")
        if any(not self.range_start <= row.date <= self.range_end for row in self.holidays):
            raise ValueError("Holidays must fall inside the maintained date range")
        if any(not self.range_start <= row.date <= self.range_end for row in self.date_overrides):
            raise ValueError("Date overrides must fall inside the maintained date range")
        return self


def calendar_read(db, lock=False):
    query = select(OfficeCalendar).where(OfficeCalendar.id == 1)
    record = db.scalar(query.with_for_update().execution_options(populate_existing=True) if lock else query)
    return {"version": record.version if record else 0,
            "settings": CalendarSettings.model_validate(record.settings).model_dump(mode="json") if record else CalendarSettings().model_dump(mode="json")}


def effective_day(hours, common, weekday, closed=False):
    pauses = hours.breaks
    if pauses is None:
        pauses = [pause for pause in (common.breaks if common else []) or [] if hours.start <= pause.start < pause.end <= hours.end]
    return Day(weekday=weekday, closed=closed or hours.closed, start=hours.start, end=hours.end, breaks=pauses)


def windows(settings, day):
    if not settings.range_start <= day <= settings.range_end or any(row.date == day for row in settings.holidays):
        return []
    override = next((row for row in settings.date_overrides if row.date == day), None)
    office = effective_day(override, settings.common, day.weekday()) if override else next(row for row in settings.week if row.weekday == day.weekday())
    if office.closed:
        return []
    result, cursor = [], office.start
    for pause in sorted(office.breaks, key=lambda row: row.start):
        if cursor < pause.start:
            result.append((cursor, pause.start))
        cursor = pause.end
    if cursor < office.end:
        result.append((cursor, office.end))
    return result


def schedule_times(db, requested, count, minutes, expected_version=None):
    calendar = calendar_read(db, True)
    if expected_version is not None and expected_version != calendar["version"]:
        raise HTTPException(409, "Office calendar changed; refresh the scheduling preview")
    settings = CalendarSettings.model_validate(calendar["settings"])
    duration = timedelta(minutes=minutes)
    if not settings.enabled:
        return [requested + index * duration for index in range(count)]
    zone = ZoneInfo(settings.timezone)
    cursor = requested.astimezone(zone)
    if not settings.range_start <= cursor.date() <= settings.range_end:
        raise HTTPException(422, "Choose a start date inside the maintained office calendar range")
    result, day = [], cursor.date()
    while day <= settings.range_end:
        for start, end in windows(settings, day):
            slot = max(cursor, datetime.combine(day, start, zone))
            closing = datetime.combine(day, end, zone)
            while slot + duration <= closing:
                result.append(slot.astimezone(timezone.utc))
                if len(result) == count:
                    return result
                slot += duration
        day += timedelta(days=1)
        cursor = datetime.combine(day, time(), zone)
    raise HTTPException(422, "Not enough office slots in the maintained range; ask an administrator to extend it")
