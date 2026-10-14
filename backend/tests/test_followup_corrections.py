import asyncio
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import UUID, uuid4
import pytest
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker
from app.core.config import get_settings
from app.core.links import application_origin, interview_link, reachable_meeting_link
from app.modules.cvs.models import SyntheticTranscriptBatch, SyntheticTranscriptItem
from app.modules.cvs.transcript_generation import scenario
from app.modules.cvs.transcript_generation_worker import TranscriptGenerationWorker
from app.modules.interviews.models import Interview, InterviewAudioChunk
from app.modules.scheduling.service import CalendarSettings, windows
from test_assessments import assessment_sources
from test_interview_analysis import analysis_provider
from test_auth import login
from test_interview_sessions import session_setup


@pytest.mark.parametrize("origin", ["http://192.168.1.20:8080", "http://10.0.0.4:8081", "http://172.20.1.2:8080", "https://example.com"])
def test_lan_and_https_origins_are_supported(origin):
    assert application_origin(SimpleNamespace(application_base_url=origin)) == origin


@pytest.mark.parametrize("origin", ["http://8.8.8.8", "http://example.com", "http://user:password@192.168.1.2", "http://192.168.1.2/path", "http://192.168.1.2:99999"])
def test_invalid_or_public_http_origins_are_rejected(origin):
    with pytest.raises(HTTPException):
        application_origin(SimpleNamespace(application_base_url=origin))


def test_meeting_defaults_and_loopback_links_use_host_origin(monkeypatch):
    monkeypatch.setattr(get_settings(), "application_base_url", "http://192.168.1.20:8080")
    assert interview_link() == "http://192.168.1.20:8080/candidate/interviews"
    assert reachable_meeting_link("http://localhost:8080/candidate/interviews?room=1") == "http://192.168.1.20:8080/candidate/interviews?room=1"
    assert reachable_meeting_link("https://meet.example.com/session") == "https://meet.example.com/session"


def common_calendar():
    return {"enabled": True, "timezone": "Asia/Dhaka", "range_start": "2030-01-01", "range_end": "2030-01-07",
        "common": {"start": "09:00", "end": "17:00", "breaks": [{"label": "Lunch", "start": "12:00", "end": "13:00"}]},
        "weekly_holidays": [5, 6], "weekday_overrides": [{"weekday": 4, "start": "09:00", "end": "12:00"}],
        "date_overrides": [{"date": "2030-01-06", "start": "10:00", "end": "14:00"}], "holidays": []}


def test_common_calendar_inherits_lunch_only_when_it_fits():
    from datetime import date, time
    settings = CalendarSettings.model_validate(common_calendar())
    assert settings.week[4].breaks == []
    assert settings.week[5].closed and settings.week[6].closed
    assert windows(settings, date(2030, 1, 6)) == [(time(10), time(12)), (time(13), time(14))]
    assert windows(settings, date(2030, 1, 5)) == []
    value = common_calendar()
    value["holidays"] = [{"date": "2030-01-06", "label": "Holiday"}]
    assert windows(CalendarSettings.model_validate(value), date(2030, 1, 6)) == []


def test_common_calendar_is_persisted_and_legacy_closed_breaks_do_not_block(admin_client, db):
    response = admin_client.put("/api/v1/scheduling/calendar", json={"version": 0, "settings": common_calendar()})
    assert response.status_code == 200, response.text
    read = admin_client.get("/api/v1/scheduling/calendar").json()
    assert read["settings"]["common"]["start"].startswith("09:00")
    assert read["settings"]["week"][4]["breaks"] == []
    from app.modules.scheduling.service import Day
    assert Day(weekday=4, closed=True, start="09:00", end="12:00", breaks=[{"label": "Lunch", "start": "13:00", "end": "14:00"}]).closed


@pytest.mark.parametrize("change", ["overlap", "duplicate-weekday", "out-of-range-date"])
def test_common_calendar_rejects_invalid_explicit_overrides(change):
    value = common_calendar()
    if change == "overlap":
        value["common"]["breaks"].append({"label": "Overlap", "start": "12:30", "end": "13:30"})
    elif change == "duplicate-weekday":
        value["weekday_overrides"].append(value["weekday_overrides"][0])
    else:
        value["date_overrides"][0]["date"] = "2031-01-01"
    with pytest.raises(ValueError):
        CalendarSettings.model_validate(value)


def test_variations_cover_all_27_combinations():
    values = [scenario(index) for index in range(27)]
    assert len({json.dumps(value, sort_keys=True) for value in values}) == 27
    assert scenario(27) == scenario(0)


def generation_payload(values, **extra):
    return {"cv_ids": [str(values["cv"].id)], "provider": "ollama", "model": "text-model", "questions": 2, "max_attempts": 1, **extra}


def output():
    return {"exchanges": [{"question": "How do you build Python APIs?", "answer": "I use FastAPI and test endpoints."},
                          {"question": "How do you verify an API?", "answer": "I use pytest integration tests."}]}


def endpoint(values):
    return f'/api/v1/cvs/jobs/{values["job"].id}/dummy-transcripts'


def processor(db, provider):
    async def immediate(_):
        pass
    return TranscriptGenerationWorker(sessionmaker(bind=db.get_bind(), expire_on_commit=False), provider, sleep=immediate)


def test_llm_generation_is_queued_bulk_survives_logout_and_marks_synthetic(client, db, assessment_sources, analysis_provider):
    values = assessment_sources
    before = db.scalar(select(func.count()).select_from(Interview))
    response = client.post(endpoint(values), json=generation_payload(values, rounds_per_cv=3))
    assert response.status_code == 202, response.text
    assert response.json()["total"] == 3
    assert len({json.dumps(item["scenario"], sort_keys=True) for item in response.json()["items"]}) == 3
    assert db.scalar(select(func.count()).select_from(Interview)) == before
    assert client.post(endpoint(values), json=generation_payload(values)).status_code == 409
    analysis_provider.output = output()
    client.post("/api/v1/auth/logout")
    worker = processor(db, analysis_provider)
    assert asyncio.run(worker.run_one()) and asyncio.run(worker.run_one()) and asyncio.run(worker.run_one())
    db.expire_all()
    batch = db.get(SyntheticTranscriptBatch, UUID(response.json()["id"]))
    assert batch.status == "succeeded"
    generated = db.scalars(select(Interview).where(Interview.synthetic.is_(True))).all()
    assert len(generated) == 3
    assert all(row.status == "completed" and row.cv_id == values["cv"].id and row.candidate_joined_at is None for row in generated)
    for interview in generated:
        turns = db.scalars(select(InterviewAudioChunk).where(InterviewAudioChunk.interview_id == interview.id)).all()
        assert len(turns) == 4 and {row.speaker for row in turns} == {"interviewer", "candidate"}
        assert all(row.audio is None for row in turns)
    login(client)
    assert client.get(endpoint(values)).json()[0]["counts"]["succeeded"] == 3
    directory = client.get("/api/v1/candidates/directory").json()["candidates"]
    assert directory[0]["appointed"] == 1 and directory[0]["participated"] == 0
    assert client.delete("/api/v1/interview-sessions/" + str(generated[0].id)).status_code == 204
    db.expire_all()
    assert db.scalar(select(SyntheticTranscriptItem).where(SyntheticTranscriptItem.interview_id.is_(None)))
    login(client, "candidate")
    assert client.get(endpoint(values)).status_code == 403


def test_generation_cancellation_closes_provider_and_prevents_late_save(client, db, assessment_sources, analysis_provider):
    values = assessment_sources
    response = client.post(endpoint(values), json=generation_payload(values))
    assert response.status_code == 202
    analysis_provider.output = output()
    async def execute():
        analysis_provider.started, analysis_provider.finish = asyncio.Event(), asyncio.Event()
        task = asyncio.create_task(processor(db, analysis_provider).run_one())
        await analysis_provider.started.wait()
        assert client.post(endpoint(values) + "/" + response.json()["id"] + "/cancel").status_code == 200
        await asyncio.wait_for(task, 3)
    asyncio.run(execute())
    db.expire_all()
    assert analysis_provider.closed
    assert not db.scalar(select(Interview.id).where(Interview.synthetic.is_(True)))
    assert db.scalar(select(SyntheticTranscriptItem)).status == "cancelled"


def test_generation_rejects_changed_cv_and_releases_failed_selection(client, db, assessment_sources, analysis_provider):
    values = assessment_sources
    response = client.post(endpoint(values), json=generation_payload(values))
    assert response.status_code == 202
    values["cv"].sections = [{"location": "page 1", "text": "Different CV content."}]
    db.commit()
    analysis_provider.output = output()
    asyncio.run(processor(db, analysis_provider).run_one())
    db.expire_all()
    assert db.scalar(select(SyntheticTranscriptItem)).status == "failed"
    assert not db.scalar(select(Interview.id).where(Interview.synthetic.is_(True)))


def test_generation_bounded_retries_and_invalid_selection(client, db, assessment_sources, analysis_provider):
    values = assessment_sources
    assert client.post(endpoint(values), json=generation_payload(values, cv_ids=[str(uuid4())])).status_code == 409
    assert client.post(endpoint(values), json=generation_payload(values, cv_ids=[str(values["cv"].id)] * 2)).status_code == 422
    response = client.post(endpoint(values), json=generation_payload(values, max_attempts=2))
    assert response.status_code == 202
    analysis_provider.output = {}
    asyncio.run(processor(db, analysis_provider).run_one())
    db.expire_all()
    row = db.scalar(select(SyntheticTranscriptItem))
    assert row.status == "failed" and row.attempts == 2 and row.interview_id is None


def test_generation_recovers_without_duplicate_saved_round(client, db, assessment_sources, analysis_provider):
    values = assessment_sources
    assert client.post(endpoint(values), json=generation_payload(values, max_attempts=2)).status_code == 202
    worker = processor(db, analysis_provider)
    state = worker.claim()
    worker.change(state["id"], attempts=1)
    worker.recover()
    analysis_provider.output = output()
    assert asyncio.run(worker.run_one())
    assert not asyncio.run(worker.run_one())
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Interview).where(Interview.synthetic.is_(True))) == 1


def test_generation_stops_after_ownership_change_and_validates_text_model(client, db, assessment_sources, analysis_provider):
    values = assessment_sources
    assert client.post(endpoint(values), json=generation_payload(values, model="whisper-not-a-text-model")).status_code == 422
    assert client.post(endpoint(values), json=generation_payload(values)).status_code == 202
    values["job"].owner_id = None
    db.commit()
    async def forbidden_call(*args, **kwargs):
        raise AssertionError("Ownership loss must be detected before contacting the model")
        yield ""
    analysis_provider.stream_text = forbidden_call
    asyncio.run(processor(db, analysis_provider).run_one())
    db.expire_all()
    assert db.scalar(select(SyntheticTranscriptItem)).status == "failed"


def test_retired_admin_link_endpoints_are_removed(admin_client, db):
    assert admin_client.get("/api/v1/admin/jobs").status_code == 404
    assert admin_client.get("/api/v1/admin/candidates").status_code == 404
    assert admin_client.patch(f"/api/v1/admin/jobs/{uuid4()}/owner", json={"owner_id": None}).status_code == 404
    assert admin_client.patch(f"/api/v1/admin/candidates/{uuid4()}/account", json={"user_id": None}).status_code == 404
    assert admin_client.get("/api/v1/admin/users").status_code == 200


def test_sessions_sort_by_creation_and_expose_creation_only_as_metadata(client, db):
    value = session_setup(client, db)
    older = db.get(Interview, UUID(value["id"]))
    older.scheduled_at = datetime(2031, 1, 1, tzinfo=timezone.utc)
    older.created_at = datetime(2026, 10, 1, tzinfo=timezone.utc)
    newer = Interview(job_id=older.job_id, candidate_id=older.candidate_id, scheduled_at=datetime(2030, 1, 1, tzinfo=timezone.utc),
        created_at=datetime(2026, 10, 2, tzinfo=timezone.utc))
    db.add(newer)
    db.commit()
    rows = client.get("/api/v1/interview-sessions").json()
    assert rows[0]["id"] == str(newer.id) and rows[1]["id"] == str(older.id)
    assert "created_at" in rows[0]
