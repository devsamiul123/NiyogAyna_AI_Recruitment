import asyncio
import json
from datetime import datetime, timedelta, timezone
from uuid import UUID
import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
from app.modules.interviews.models import InterviewAudioChunk
from app.modules.analysis_reports.analysis.analysis import validate_output
from app.modules.analysis_reports.analysis.models import InterviewAnalysis
from app.modules.analysis_reports.analysis.service import snapshot
from app.modules.analysis_reports.analysis.worker import AnalysisWorker
from app.modules.analysis_reports.batches.models import ReviewBatch, ReviewItem
from app.modules.analysis_reports.batches.worker import InterviewReviewWorker
from app.shared.scheduling.service import CalendarSettings, schedule_times
from test_interview_analysis import analysis_provider, completed, qa_result, review
from test_auth import login
from test_assessments import assessment_sources
from test_interview_sessions import session_setup


def policy():
    return {"enabled": True, "timezone": "Asia/Dhaka", "range_start": "2030-01-01", "range_end": "2030-01-07",
            "week": [{"weekday": index, "closed": index == 6, "start": "09:00", "end": "17:00",
                      "breaks": [{"start": "12:00", "end": "13:00", "label": "Lunch"}]} for index in range(7)],
            "holidays": [{"date": "2030-01-02", "label": "Holiday"}]}


def test_calendar_is_admin_only_and_defaults_to_anytime(client, db):
    start = datetime(2030, 1, 1, 23, tzinfo=timezone.utc)
    assert schedule_times(db, start, 2, 30) == [start, start + timedelta(minutes=30)]
    assert client.put("/api/v1/office-calendar/calendar", json={"version": 0, "settings": policy()}).status_code == 403
    login(client, "candidate")
    assert client.get("/api/v1/office-calendar/calendar").status_code == 403


def test_calendar_skips_breaks_closing_holidays_and_limits_range(admin_client, db):
    response = admin_client.put("/api/v1/office-calendar/calendar", json={"version": 0, "settings": policy()})
    assert response.status_code == 200, response.text
    assert admin_client.put("/api/v1/office-calendar/calendar", json={"version": 0, "settings": policy()}).status_code == 409
    slots = schedule_times(db, datetime(2030, 1, 1, 5, 45, tzinfo=timezone.utc), 2, 30, 1)
    assert [value.isoformat() for value in slots] == ["2030-01-01T07:00:00+00:00", "2030-01-01T07:30:00+00:00"]
    slots = schedule_times(db, datetime(2030, 1, 1, 10, 45, tzinfo=timezone.utc), 1, 30, 1)
    assert slots == [datetime(2030, 1, 3, 3, tzinfo=timezone.utc)]
    from fastapi import HTTPException
    with pytest.raises(HTTPException, match="") as error:
        schedule_times(db, datetime(2030, 1, 8, 3, tzinfo=timezone.utc), 1, 30)
    assert error.value.status_code == 422
    with pytest.raises(HTTPException):
        schedule_times(db, datetime(2030, 1, 7, 10, 45, tzinfo=timezone.utc), 1, 30)
    login(admin_client)
    preview = admin_client.post("/api/v1/office-calendar/preview", json={"local_start": "2030-01-01T11:45", "count": 2, "interval_minutes": 30, "calendar_version": 1})
    assert preview.status_code == 200, preview.text
    assert preview.json()["appointments"][0]["start"].startswith("2030-01-01T07:00")


@pytest.mark.parametrize("change", ["overlap", "holiday-range", "duplicate-day", "missing-end"])
def test_calendar_rejects_inconsistent_rules(change):
    value = policy()
    if change == "overlap":
        value["week"][0]["breaks"].append({"start": "12:30", "end": "13:30", "label": "Overlap"})
    elif change == "holiday-range":
        value["holidays"][0]["date"] = "2031-01-01"
    elif change == "duplicate-day":
        value["week"][0]["weekday"] = 1
    else:
        value["range_end"] = None
    with pytest.raises(ValueError):
        CalendarSettings.model_validate(value)


def test_manual_single_bulk_and_legacy_scheduling_follow_calendar(client, db):
    value = session_setup(client, db)
    from app.shared.scheduling.models import OfficeCalendar
    calendar = db.get(OfficeCalendar, 1)
    calendar.settings, calendar.version = policy(), 1
    db.commit()
    payload = {"job_id": value["job_id"], "candidate_id": value["candidate_id"], "scheduled_at": "2030-01-01T05:45:00Z", "calendar_version": 1}
    response = client.post("/api/v1/interviews/sessions", json=payload)
    assert response.status_code == 201, response.text
    assert response.json()["scheduled_at"].startswith("2030-01-01T07:00")
    assert client.post("/api/v1/interviews/sessions", json=payload).status_code == 409
    bulk = {"job_id": value["job_id"], "candidate_ids": [value["candidate_id"]], "scheduled_at": "2030-01-01T10:45:00Z", "calendar_version": 1}
    response = client.post("/api/v1/interviews/sessions/bulk", json=bulk)
    assert response.status_code == 201, response.text
    assert response.json()[0]["scheduled_at"].startswith("2030-01-03T03:00")
    assert client.post("/api/v1/interviews/sessions/bulk", json={**bulk, "calendar_version": 0}).status_code == 409
    legacy = {key: payload[key] for key in ["job_id", "candidate_id", "scheduled_at"]}
    assert client.post("/api/v1/interviews", json=legacy).status_code == 409
    assert client.post("/api/v1/interviews", json={**legacy, "scheduled_at": "2020-01-01T03:00:00Z"}).status_code == 422
    assert client.post("/api/v1/interviews/sessions/bulk", json={**bulk, "scheduled_at": "2030-01-08T03:00:00Z"}).status_code == 422


def test_nullable_qa_and_unrelated_conversation_keep_evidence_checks(client, db):
    path, interview = completed(client, db)
    review(client, path)
    source = snapshot(db, interview)
    result = validate_output("qa", '{"pairs":null,"coverage":null}', source)
    assert result["pairs"] == [] and result["conversation_status"] == "uncertain"
    result = validate_output("qa", json.dumps({"conversation_status": "no_interview", "conversation_evidence": [
        {"quote": source["turns"][0]["text"]}]}), source)
    assert result["conversation_status"] == "no_interview"
    gapped = validate_output("qa", json.dumps({
        "conversation_status": "no_interview", "conversation_evidence": [{"quote": source["turns"][0]["text"]}]}),
        {**source, "capture_gaps": [{"start_ms": 3000, "duration_ms": 1000}]})
    assert gapped["conversation_status"] == "uncertain"
    with pytest.raises(ValueError):
        validate_output("qa", '{"conversation_evidence":[{"quote":"fabricated"}]}', source)
    output = qa_result(source)
    output["pairs"][0]["accuracy"] = None
    result = validate_output("qa", json.dumps(output), source)
    assert result["pairs"][0]["accuracy"]["score"] is None


def test_bulk_queue_survives_logout_excludes_saved_and_cascades(client, db, analysis_provider):
    path, interview = completed(client, db)
    review(client, path)
    endpoint = f"/api/v1/analysis-reports/jobs/{interview.job_id}/reviews/qa"
    listed = client.get(endpoint).json()
    assert listed["entries"][0]["selectable"]
    payload = {"interview_ids": [str(interview.id)], "settings": {"provider": "ollama", "model": "text-model"}}
    response = client.post(endpoint, json=payload)
    assert response.status_code == 202, response.text
    assert client.post(endpoint, json=payload).status_code == 409
    assert client.post(path + "/qa", json=payload["settings"]).status_code == 409
    factory = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
    client.post("/api/v1/auth/logout")
    InterviewReviewWorker(factory).run_one()
    db.expire_all()
    row = db.scalar(select(InterviewAnalysis))
    analysis_provider.output = qa_result(row.source)
    asyncio.run(AnalysisWorker(factory, analysis_provider).run_one())
    InterviewReviewWorker(factory).run_one()
    login(client)
    assert client.get(endpoint).json()["entries"] == []
    assert not client.get(endpoint + "?status=analyzed").json()["entries"][0]["selectable"]
    assert client.post(endpoint, json=payload).status_code == 409
    assert client.delete("/api/v1/interviews/sessions/" + str(interview.id)).status_code == 204
    db.expire_all()
    assert not db.scalar(select(ReviewItem))


def test_cancel_batch_and_empty_qa_skip_provider(client, db, analysis_provider):
    path, interview = completed(client, db, mixed=False)
    for chunk in db.scalars(select(InterviewAudioChunk)):
        db.delete(chunk)
    from uuid import uuid4
    db.add(InterviewAudioChunk(interview_id=interview.id, client_id=uuid4(), speaker="candidate",
        offset_ms=0, duration_ms=1000, status="discarded", audio=None, result=[]))
    db.commit()
    endpoint = f"/api/v1/analysis-reports/jobs/{interview.job_id}/reviews/qa"
    payload = {"interview_ids": [str(interview.id)], "settings": {"provider": "ollama", "model": "text-model"}}
    batch = client.post(endpoint, json=payload)
    assert batch.status_code == 202, batch.text
    assert client.post(f'/api/v1/reviews/batches/{batch.json()["id"]}/cancel').status_code == 200
    factory = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
    InterviewReviewWorker(factory).run_one()
    assert not db.scalar(select(InterviewAnalysis))
    assert client.post(endpoint, json=payload).status_code == 202
    InterviewReviewWorker(factory).run_one()
    async def must_not_call(*args, **kwargs):
        raise AssertionError("An empty transcript must not call a model")
    analysis_provider.stream_text = must_not_call
    asyncio.run(AnalysisWorker(factory, analysis_provider).run_one())
    db.expire_all()
    row = db.scalar(select(InterviewAnalysis))
    assert row.status == "succeeded" and row.result["conversation_status"] == "uncertain"
    assert any("discarded" in warning for warning in row.result["warnings"])


def test_assessment_batch_saves_once_without_model_and_reports(client, db, assessment_sources):
    values = assessment_sources
    interview = values["interview"]
    endpoint = f"/api/v1/analysis-reports/jobs/{interview.job_id}/reviews/assessment"
    response = client.post(endpoint, json={"interview_ids": [str(interview.id)]})
    assert response.status_code == 202, response.text
    factory = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
    InterviewReviewWorker(factory).run_one()
    saved = client.get(values["path"]).json()["saved"]
    assert saved and not saved["stale"]
    assert client.post(endpoint, json={"interview_ids": [str(interview.id)]}).status_code == 409
    same = client.post(values["path"], json={"source_hash": saved["source_hash"]}).json()
    assert same["saved_at"] == saved["saved_at"]
    assert client.get(values["path"] + "/report").status_code == 200
    login(client, "candidate")
    assert client.get(endpoint).status_code == 403


def test_batch_rejects_cross_job_and_stale_queued_sources(client, db, analysis_provider):
    path, interview = completed(client, db)
    review(client, path)
    _, other = completed(client, db)
    endpoint = f"/api/v1/analysis-reports/jobs/{interview.job_id}/reviews/qa"
    settings = {"provider": "ollama", "model": "text-model"}
    assert client.post(endpoint, json={"interview_ids": [str(other.id)], "settings": settings}).status_code == 404
    response = client.post(endpoint, json={"interview_ids": [str(interview.id)], "settings": settings})
    assert response.status_code == 202
    from app.modules.jobs.models import Job
    db.get(Job, interview.job_id).description += " Changed requirements."
    db.commit()
    InterviewReviewWorker(sessionmaker(bind=db.get_bind(), expire_on_commit=False)).run_one()
    db.expire_all()
    item = db.scalar(select(ReviewItem))
    assert item.status == "failed" and "Sources changed" in item.error_message
    assert not db.scalar(select(InterviewAnalysis))


def test_cancel_dispatched_batch_cancels_only_its_current_analysis(client, db, analysis_provider):
    path, interview = completed(client, db)
    review(client, path)
    response = client.post(f"/api/v1/analysis-reports/jobs/{interview.job_id}/reviews/qa", json={
        "interview_ids": [str(interview.id)], "settings": {"provider": "ollama", "model": "text-model"}})
    assert response.status_code == 202
    factory = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
    InterviewReviewWorker(factory).run_one()
    assert client.post(f'/api/v1/reviews/batches/{response.json()["id"]}/cancel').status_code == 200
    assert not asyncio.run(AnalysisWorker(factory, analysis_provider).run_one())
    db.expire_all()
    assert db.scalar(select(InterviewAnalysis)).status == "cancelled"
    assert db.scalar(select(ReviewItem)).status == "cancelled"
