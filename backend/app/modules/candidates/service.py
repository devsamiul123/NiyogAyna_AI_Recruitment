from fastapi import HTTPException
from sqlalchemy import delete, select
from app.core.logging import log_event
from app.modules.applications.models import ApplicationCV, CVFileCleanup, JobApplication
from app.modules.candidates.models import Candidate
from app.modules.interviews.models import Interview
from app.modules.jobs.models import Job


def delete_candidates(db, identifiers, owner_id):
    job_ids = db.scalars(select(Candidate.job_id).join(Job).where(Candidate.id.in_(identifiers), Job.owner_id == owner_id)).all()
    db.scalars(select(Job).where(Job.id.in_(job_ids)).order_by(Job.id).with_for_update()).all()
    records = db.scalars(select(Candidate).join(Job).where(Candidate.id.in_(identifiers), Job.owner_id == owner_id)
        .order_by(Candidate.id).with_for_update()).all()
    if len(records) != len(identifiers):
        raise HTTPException(404, "Every candidate must belong to your jobs")
    interviews = db.scalars(select(Interview).where(Interview.candidate_id.in_(identifiers)).order_by(Interview.id).with_for_update()).all()
    application_ids = select(JobApplication.id).where(JobApplication.candidate_id.in_(identifiers))
    cv_ids = set(db.scalars(select(ApplicationCV.id).where(ApplicationCV.application_id.in_(application_ids))))
    cv_ids.update(row.cv_id for row in interviews if row.cv_id)
    shared_applications = select(ApplicationCV.application_id).where(ApplicationCV.id.in_(cv_ids))
    if cv_ids and db.scalar(select(JobApplication.id).where(JobApplication.id.in_(shared_applications),
        JobApplication.candidate_id.not_in(identifiers)).limit(1)):
        raise HTTPException(409, "A linked CV belongs to another candidate's application; unlink it before deletion")
    if cv_ids and db.scalar(select(Interview.id).where(Interview.cv_id.in_(cv_ids), Interview.candidate_id.not_in(identifiers)).limit(1)):
        raise HTTPException(409, "A linked CV is shared by another candidate; unlink it before deletion")
    if cv_ids and db.scalar(select(ApplicationCV.id).where(ApplicationCV.id.in_(cv_ids), ApplicationCV.job_id.not_in(job_ids)).limit(1)):
        raise HTTPException(409, "A linked CV belongs to another job; unlink it before deletion")
    for identifier in cv_ids:
        if not db.scalar(select(CVFileCleanup.id).where(CVFileCleanup.file_id == identifier)):
            db.add(CVFileCleanup(file_id=identifier))
    db.execute(delete(Interview).where(Interview.candidate_id.in_(identifiers)))
    db.execute(delete(ApplicationCV).where(ApplicationCV.id.in_(cv_ids)))
    db.execute(delete(Candidate).where(Candidate.id.in_(identifiers)))
    db.commit()
    log_event("PRIVACY", "candidate_records_deleted", count=len(records))
    return [row.id for row in interviews]
