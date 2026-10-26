from fastapi import HTTPException
from sqlalchemy import case, delete, func, literal, select, union_all
from app.shared.ai.models import AIJob, AIJobEvent
from app.shared.ai.service import ACTIVE
from app.modules.candidates.models import Candidate
from app.modules.interviews.models import Interview
from app.modules.jobs.models import Job, JobVersion, JobManualUpdate


def owned_job(db, job_id, user_id):
    job = db.scalar(select(Job).where(Job.id == job_id, Job.owner_id == user_id).with_for_update().execution_options(populate_existing=True))
    if not job:
        raise HTTPException(404, "Job not found")
    return job


def check_version(job, base_version):
    if base_version != job.current_version:
        raise HTTPException(409, "The saved JD changed; reload it before continuing")


def clear_approval(job):
    job.approved_version, job.approved_at = None, None
    if job.intake_status == "open":
        job.intake_status = "closed"


def next_version(db, job):
    return max(job.current_version, db.scalar(select(func.max(JobVersion.version)).where(JobVersion.job_id == job.id)) or 0) + 1


def ensure_saved_version(db, job):
    if not job.current_version and job.description.strip():
        advance_version(db, job)


def advance_version(db, job):
    job.current_version = next_version(db, job)
    clear_approval(job)


def ensure_idle(db, job):
    if db.scalar(select(AIJob.id).where(AIJob.target_job_id == job.id, AIJob.status.in_(ACTIVE)).limit(1)):
        raise HTTPException(409, "Wait for the current generation or revision to finish")


def delete_job_records(db, job):
    from app.modules.jobs.workspace.models import JobWorkspaceEvent
    from app.shared.applications.models import JobApplication
    from app.shared.applications.service import schedule_application_cleanup
    from app.modules.jobs.publishing.models import JobPosting
    from app.modules.jobs.publishing.service import schedule_posting_cleanup
    from app.modules.cv_workspace.collection.service import schedule_job_cv_cleanup
    schedule_job_cv_cleanup(db, [job.id])
    schedule_application_cleanup(db, JobApplication.job_id == job.id)
    schedule_posting_cleanup(db, [job.id])
    db.execute(delete(JobPosting).where(JobPosting.job_id == job.id))
    requests = select(AIJob.id).where(AIJob.target_job_id == job.id)
    db.execute(delete(Interview).where(Interview.job_id == job.id))
    db.execute(delete(Candidate).where(Candidate.job_id == job.id))
    db.execute(delete(JobVersion).where(JobVersion.job_id == job.id))
    db.execute(delete(JobManualUpdate).where(JobManualUpdate.job_id == job.id))
    db.execute(delete(JobWorkspaceEvent).where(JobWorkspaceEvent.job_id == job.id))
    db.execute(delete(AIJobEvent).where(AIJobEvent.job_id.in_(requests)))
    db.execute(delete(AIJob).where(AIJob.target_job_id == job.id))
    db.delete(job)


def history(db, job_id, offset=0, limit=20):
    legacy_version = select(JobVersion.version).where(JobVersion.ai_job_id == AIJob.id).order_by(JobVersion.version.desc()).limit(1).scalar_subquery()
    legacy_status = select(JobVersion.status).where(JobVersion.ai_job_id == AIJob.id).order_by(JobVersion.version.desc()).limit(1).scalar_subquery()
    requests = select(AIJob.id, AIJob.workflow, AIJob.prompt, AIJob.provider, AIJob.model, AIJob.status,
                      AIJob.base_version, func.coalesce(AIJob.result_version, legacy_version).label("version"),
                      func.coalesce(legacy_status, case((AIJob.result_version.is_not(None), literal("accepted")), else_=None)).label("revision_status"),
                      AIJob.error_message, AIJob.created_at).where(AIJob.target_job_id == job_id)
    manual = select(JobManualUpdate.id, literal("manual_update").label("workflow"), JobManualUpdate.message.label("prompt"),
                    literal(None).label("provider"), literal(None).label("model"), literal("succeeded").label("status"),
                    JobManualUpdate.base_version, JobManualUpdate.version, literal("accepted").label("revision_status"),
                    literal(None).label("error_message"), JobManualUpdate.created_at).where(JobManualUpdate.job_id == job_id)
    records = union_all(requests, manual).subquery()
    rows = db.execute(select(records).order_by(records.c.created_at.desc(), records.c.id.desc()).offset(offset).limit(limit)).mappings().all()
    return {"generation_history": [dict(row) for row in rows],
            "generation_count": db.scalar(select(func.count()).select_from(records))}


def read_owned_job(db, job_id, user):
    job = db.scalar(select(Job).where(Job.id == job_id, Job.owner_id == user.id))
    if not job:
        raise HTTPException(404, "Job not found")
    return job
