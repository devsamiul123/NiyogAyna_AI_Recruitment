from datetime import datetime, timezone
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from app.integrations.ai import ProviderError
from app.shared.ai.dependencies import ProviderClient
from app.shared.auth.dependencies import CurrentUser, Database, require_interviewer
from app.modules.candidates.models import Candidate
from app.shared.applications.models import ApplicationCV
from app.modules.interviews.models import Interview
from app.modules.jobs.models import Job
from app.modules.analysis_reports.analysis.models import InterviewAnalysis, TranscriptReview
from app.modules.analysis_reports.analysis.schemas import AnalysisInput, ReviewInput
from app.modules.analysis_reports.analysis.service import ACTIVE, KINDS, analysis_read, fingerprint, owned_interview, queue_analysis, save_review, transcript_source

router = APIRouter(tags=["Interview evidence analysis"], dependencies=[Depends(require_interviewer)])


@router.get("")
def list_completed_interviews(user: CurrentUser, db: Database, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    rows = db.execute(select(Interview, Job.title, Candidate.full_name).select_from(Interview).join(Job, Job.id == Interview.job_id).join(Candidate, Candidate.id == Interview.candidate_id).where(
        Job.owner_id == user.id, Interview.status == "completed").order_by(Interview.ended_at.desc(), Interview.id).offset(offset).limit(limit)).all()
    return [{"id": interview.id, "job_id": interview.job_id, "candidate_id": interview.candidate_id,
             "job_title": job, "candidate_name": candidate, "ended_at": interview.ended_at} for interview, job, candidate in rows]


@router.get("/{interview_id}")
def read_interview_analysis(interview_id: UUID, user: CurrentUser, db: Database):
    interview = owned_interview(db, interview_id, user)
    job, candidate = db.get(Job, interview.job_id), db.get(Candidate, interview.candidate_id)
    cv = db.get(ApplicationCV, interview.cv_id) if interview.cv_id else None
    error, turns = None, []
    try:
        turns = transcript_source(db, interview, allow_empty=True)
    except HTTPException as exc:
        error = exc.detail
    review = db.scalar(select(TranscriptReview).where(TranscriptReview.interview_id == interview.id))
    review_current = bool(review and review.transcript_hash == fingerprint(turns))
    review_required = not review_current and any(row["speaker"] not in {"interviewer", "candidate"} for row in turns)
    rows = db.scalars(select(InterviewAnalysis).where(InterviewAnalysis.interview_id == interview.id)).all()
    return {"interview_id": interview.id, "status": interview.status, "synthetic": interview.synthetic, "candidate_name": candidate.full_name, "job_title": job.title,
            "job_version": job.current_version, "job_id": job.id, "cv_id": interview.cv_id, "cv_ready": bool(cv and cv.job_id == job.id and cv.sections),
            "turns": turns, "transcript_hash": fingerprint(turns), "transcript_error": error,
            "review": review.segments if review_current else None, "review_required": review_required,
            "features": KINDS, "analyses": [analysis_read(db, row, interview) for row in rows]}


@router.put("/{interview_id}/transcript-review")
def review_transcript(interview_id: UUID, payload: ReviewInput, user: CurrentUser, db: Database):
    interview = owned_interview(db, interview_id, user, True)
    if interview.status != "completed":
        raise HTTPException(409, "Complete the interview before reviewing")
    save_review(db, interview, payload)
    return {"saved": True}


@router.post("/{interview_id}/{kind}", status_code=202)
async def start_analysis(interview_id: UUID, kind: str, payload: AnalysisInput, user: CurrentUser, db: Database, providers: ProviderClient):
    owned_interview(db, interview_id, user)
    if kind not in KINDS:
        raise HTTPException(404, "Analysis feature not found")
    try:
        if payload.model not in {row["id"] for row in await providers.models(payload.provider)}:
            raise HTTPException(422, "Choose an available text generation model")
    except ProviderError:
        raise HTTPException(503, "Model discovery failed; check the provider settings") from None
    interview = owned_interview(db, interview_id, user, True)
    from app.modules.analysis_reports.batches.models import ReviewBatch, ReviewItem
    if db.scalar(select(ReviewItem.id).join(ReviewBatch).where(ReviewItem.interview_id == interview.id,
        ReviewBatch.kind == kind, ReviewBatch.status.in_(["queued", "running"]), ReviewItem.status.in_(["queued", "running"]))):
        raise HTTPException(409, "This interview is already reserved in a background review batch")
    return queue_analysis(db, interview, kind, payload)


@router.post("/{interview_id}/{kind}/cancel")
def cancel_analysis(interview_id: UUID, kind: str, user: CurrentUser, db: Database):
    interview = owned_interview(db, interview_id, user, True)
    row = db.scalar(select(InterviewAnalysis).where(InterviewAnalysis.interview_id == interview.id, InterviewAnalysis.kind == kind).with_for_update())
    if not row:
        raise HTTPException(404, "Analysis not found")
    if row.status in ACTIVE:
        row.status, row.stage, row.finished_at = "cancelled", "cancelled", datetime.now(timezone.utc)
        db.commit()
    return analysis_read(db, row, interview)
