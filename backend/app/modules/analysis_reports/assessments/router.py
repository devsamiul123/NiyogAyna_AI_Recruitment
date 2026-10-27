from uuid import UUID
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from app.shared.auth.dependencies import CurrentUser, Database
from app.modules.analysis_reports.assessments.models import CandidateAssessment
from app.modules.analysis_reports.assessments.reports import report_html
from app.modules.analysis_reports.assessments.service import assessment_read, build_assessment, compare_assessments, comparison_ready, save_assessment
from app.modules.candidates.models import Candidate
from app.modules.interviews.models import Interview
from app.modules.jobs.service import owned_job, read_owned_job
from app.modules.analysis_reports.analysis.service import owned_interview

router = APIRouter(tags=["Candidate assessments"])


class SaveAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


@router.get("/jobs/{job_id}/compare")
def compare_assessment_query(job_id: UUID, user: CurrentUser, db: Database,
            interview_ids: list[UUID] = Query(min_length=2)):
    return compare_assessments(db, read_owned_job(db, job_id, user), interview_ids)


class CompareAssessments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    interview_ids: list[UUID] = Field(min_length=2)


@router.post("/jobs/{job_id}/compare")
def compare_selected_assessments(job_id: UUID, payload: CompareAssessments, user: CurrentUser, db: Database):
    return compare_assessments(db, read_owned_job(db, job_id, user), payload.interview_ids)


@router.get("/interviews/{interview_id}/report", response_class=HTMLResponse)
def export_assessment_report(interview_id: UUID, user: CurrentUser, db: Database, download: bool = False):
    interview = owned_interview(db, interview_id, user)
    row = db.scalar(select(CandidateAssessment).where(CandidateAssessment.interview_id == interview.id))
    if not row:
        raise HTTPException(409, "Save the assessment before exporting")
    value = assessment_read(db, row, interview)
    if value["stale"]:
        raise HTTPException(409, "Update the outdated assessment before exporting")
    return HTMLResponse(report_html(value), headers={
        "Content-Disposition": f'{"attachment" if download else "inline"}; filename="candidate-assessment-{row.id}.html"',
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'self'",
        "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"})


@router.get("/jobs/{job_id}/interviews")
def list_candidates(job_id: UUID, user: CurrentUser, db: Database,
                    offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    read_owned_job(db, job_id, user)
    rows = db.execute(select(Interview, Candidate, CandidateAssessment).join(Candidate, Candidate.id == Interview.candidate_id)
        .outerjoin(CandidateAssessment, CandidateAssessment.interview_id == Interview.id)
        .where(Interview.job_id == job_id, Interview.status == "completed")
        .order_by(Interview.scheduled_at.desc(), Interview.id).offset(offset).limit(limit)).all()
    return [{"interview_id": str(interview.id), "candidate_id": str(candidate.id), "name": candidate.full_name,
             "scheduled_at": interview.scheduled_at, "synthetic": interview.synthetic,
             "comparison_ready": comparison_ready(assessment_read(db, row, interview)) if row else False,
             "assessment_source_hash": row.source_hash if row else None,
             "assessment_id": str(row.id) if row else None} for interview, candidate, row in rows]


@router.get("/interviews/{interview_id}")
def read_assessment(interview_id: UUID, user: CurrentUser, db: Database):
    interview = owned_interview(db, interview_id, user)
    row = db.scalar(select(CandidateAssessment).where(CandidateAssessment.interview_id == interview.id))
    source_hash, preview, error = None, None, None
    try:
        source_hash, preview = build_assessment(db, interview)
    except HTTPException as exc:
        error = exc.detail
    return {"preview": preview, "source_hash": source_hash, "error": error,
            "saved": assessment_read(db, row, interview) if row else None}


@router.post("/interviews/{interview_id}")
def save(interview_id: UUID, payload: SaveAssessment, user: CurrentUser, db: Database):
    interview = owned_interview(db, interview_id, user)
    owned_job(db, interview.job_id, user.id)
    interview = owned_interview(db, interview_id, user, True)
    return save_assessment(db, interview, payload.source_hash)
