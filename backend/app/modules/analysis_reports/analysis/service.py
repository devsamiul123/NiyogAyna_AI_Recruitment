import hashlib
import json
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import defer
from app.shared.processing.service import processing_limits
from app.modules.interviews.models import InterviewAudioChunk
from app.modules.interviews.service import session_for
from app.modules.jobs.models import Job
from app.modules.analysis_reports.analysis.models import InterviewAnalysis, TranscriptReview
from app.modules.cv_workspace.screening.analysis import normalized, scoring_sections
from app.shared.applications.models import ApplicationCV

KINDS = {"qa": "Question and answer analysis", "claims": "CV claim verification", "scores": "Interview scoring", "quality": "Interview quality"}
ACTIVE = {"queued", "running", "retry_wait"}


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def owned_interview(db, interview_id, user, lock=False):
    record, role = session_for(db, interview_id, user, lock)
    if role != "interviewer":
        raise HTTPException(403, "Interviewer access required")
    return record


def transcript_source(db, interview, allow_empty=False):
    chunks = db.scalars(select(InterviewAudioChunk).options(defer(InterviewAudioChunk.audio)).where(
        InterviewAudioChunk.interview_id == interview.id).order_by(InterviewAudioChunk.offset_ms, InterviewAudioChunk.id)).all()
    if any(chunk.status in {"queued", "running", "failed"} for chunk in chunks):
        raise HTTPException(409, "Wait for captions to finish saving; recognition failures are automatically discarded")
    turns = [{"id": f"{chunk.id}:{index}", "source_id": f"{chunk.id}:{index}", "speaker": turn.get("speaker", chunk.speaker),
              "text": turn["text"], "start_ms": chunk.offset_ms + turn["start_ms"], "end_ms": chunk.offset_ms + turn["end_ms"]}
             for chunk in chunks if chunk.status == "ready" for index, turn in enumerate(chunk.result or [])]
    turns.sort(key=lambda row: (row["start_ms"], row["id"]))
    if not turns and not allow_empty:
        raise HTTPException(409, "A saved transcript is required")
    if len(turns) > 1500 or sum(len(row["text"]) for row in turns) > 100000:
        raise HTTPException(422, "Transcript exceeds analysis limits; no text was silently truncated")
    return turns


def reviewed_turns(db, interview, raw):
    review = db.scalar(select(TranscriptReview).where(TranscriptReview.interview_id == interview.id))
    if review:
        if review.transcript_hash != fingerprint(raw):
            if all(row["speaker"] in {"interviewer", "candidate"} for row in raw):
                return raw
            raise HTTPException(409, "Correct mixed speaker labels in the saved interview room")
        sources = {row["id"]: row for row in raw}
        return [{**sources[row["source_id"]], **row, "id": f"{row['source_id']}.r{index}"} for index, row in enumerate(review.segments)]
    if any(row["speaker"] not in {"interviewer", "candidate"} for row in raw):
        raise HTTPException(409, "Correct mixed speaker labels in the saved interview room before analysis")
    return raw


def snapshot(db, interview, kind="qa"):
    if interview.status != "completed":
        raise HTTPException(409, "Complete the interview before analysis")
    job = db.get(Job, interview.job_id)
    raw = transcript_source(db, interview, allow_empty=kind == "qa")
    turns = reviewed_turns(db, interview, raw)
    if kind == "quality" and not any(row["speaker"] == "interviewer" for row in turns):
        raise HTTPException(409, "Interviewer questions are required for this analysis")
    if kind == "scores" and not any(row["speaker"] == "candidate" for row in turns):
        raise HTTPException(409, "Candidate statements are required for interview scoring")
    source = {"job": {"id": str(job.id), "version": job.current_version, "title": job.title,
                    "description": job.description, "requirements": job.requirements or ""},
            "turns": turns, "transcript_hash": fingerprint(raw)}
    gaps = db.execute(select(InterviewAudioChunk.id, InterviewAudioChunk.speaker, InterviewAudioChunk.offset_ms,
        InterviewAudioChunk.duration_ms).where(InterviewAudioChunk.interview_id == interview.id, InterviewAudioChunk.status == "discarded")
        .order_by(InterviewAudioChunk.offset_ms, InterviewAudioChunk.id)).all()
    if gaps:
        source["capture_gaps"] = [{"id": str(row.id), "speaker": row.speaker, "start_ms": row.offset_ms,
                                   "duration_ms": row.duration_ms} for row in gaps]
    if kind == "claims":
        cv = db.get(ApplicationCV, interview.cv_id) if interview.cv_id else None
        if not cv or cv.job_id != job.id or not cv.sections:
            raise HTTPException(409, "Link this candidate’s CV and extract its text before claim verification")
        try:
            sections = scoring_sections(cv.sections, cv.screening_contact or {}, cv.profile)
        except ValueError:
            raise HTTPException(422, "CV exceeds analysis limits") from None
        if not sections:
            raise HTTPException(409, "The linked CV has no job-related text to compare")
        source["cv"] = {"id": str(cv.id), "content_hash": cv.content_hash,
                        "sections": [{**section, "id": f"cv:{index}"} for index, section in enumerate(sections)]}
    return source


def save_review(db, interview, payload):
    raw = transcript_source(db, interview)
    if payload.transcript_hash != fingerprint(raw):
        raise HTTPException(409, "The transcript changed; reload before reviewing")
    submitted = [row.model_dump() for row in payload.segments]
    ordered_ids = list(dict.fromkeys(row["source_id"] for row in submitted))
    if ordered_ids != [row["id"] for row in raw]:
        raise HTTPException(422, "Keep every source turn in its original order")
    groups = {row["id"]: [] for row in raw}
    previous = None
    closed = set()
    for row in submitted:
        if row["source_id"] != previous:
            if row["source_id"] in closed:
                raise HTTPException(422, "Split parts must remain together")
            if previous:
                closed.add(previous)
            previous = row["source_id"]
        groups[row["source_id"]].append(row["text"])
    for row in raw:
        if normalized(" ".join(groups[row["id"]])) != normalized(row["text"]):
            raise HTTPException(422, "Speaker review may split turns but must preserve all original words")
    review = db.scalar(select(TranscriptReview).where(TranscriptReview.interview_id == interview.id))
    if not review:
        review = TranscriptReview(interview_id=interview.id)
        db.add(review)
    review.transcript_hash, review.segments = fingerprint(raw), submitted
    db.commit()


def analysis_read(db, row, interview):
    try:
        stale = row.source_hash != fingerprint(snapshot(db, interview, row.kind))
    except HTTPException:
        stale = True
    return {"id": row.id, "kind": row.kind, "status": row.status, "stage": row.stage, "progress": row.progress,
            "attempts": row.attempts, "max_attempts": row.max_attempts, "provider": row.provider, "model": row.model,
            "error_message": row.error_message, "result": row.result, "stale": stale,
            "finished_at": row.finished_at, "source": row.source if row.result else None}


def queue_analysis(db, interview, kind, payload, commit=True, limits=None, review_batch_id=None):
    if kind not in KINDS:
        raise HTTPException(404, "Analysis feature not found")
    from app.modules.analysis_reports.batches.models import ReviewBatch, ReviewItem
    reservation = select(ReviewItem.id).join(ReviewBatch).where(ReviewItem.interview_id == interview.id,
        ReviewBatch.kind.in_([kind, "interview"]), ReviewBatch.status.in_(["queued", "running"]),
        ReviewItem.status.in_(["queued", "running"]))
    if review_batch_id:
        reservation = reservation.where(ReviewBatch.id != review_batch_id)
    if db.scalar(reservation.limit(1)):
        raise HTTPException(409, "This interview is already reserved by an analysis workflow")
    source = snapshot(db, interview, kind)
    from app.modules.analysis_reports.analysis.analysis import prompt_for
    try:
        prompt_for(kind, source)
    except ValueError:
        raise HTTPException(422, "Sources exceed the model input limit; no content was truncated") from None
    row = db.scalar(select(InterviewAnalysis).where(InterviewAnalysis.interview_id == interview.id, InterviewAnalysis.kind == kind))
    if row and row.status in ACTIVE:
        raise HTTPException(409, "This analysis is already queued or running")
    if row and row.status == "succeeded" and row.result and row.source_hash == fingerprint(source):
        raise HTTPException(409, "This interview already has current analysis; open its saved results")
    from sqlalchemy import func
    from app.core.config import get_settings
    if db.scalar(select(func.count()).select_from(InterviewAnalysis).where(InterviewAnalysis.status.in_(ACTIVE))) >= get_settings().ai_max_pending_jobs:
        raise HTTPException(429, "Analysis queue is full; try again later")
    limits = limits or processing_limits(db)
    if not row:
        row = InterviewAnalysis(interview_id=interview.id, kind=kind)
        db.add(row)
    row.provider, row.model = payload.provider, payload.model
    row.run_id = uuid4()
    row.status, row.stage, row.progress, row.attempts = "queued", "queued", 0, 0
    row.max_attempts, row.timeout_seconds = limits.max_attempts, limits.timeout_seconds
    row.source, row.source_hash = source, fingerprint(source)
    row.result, row.error_message, row.started_at, row.finished_at = None, None, None, None
    if commit:
        db.commit()
    else:
        db.flush()
    return analysis_read(db, row, interview)
