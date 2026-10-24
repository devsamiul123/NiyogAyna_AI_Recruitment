from sqlalchemy import delete, or_, select, update
from app.core.logging import log_event
from app.shared.ai.models import AIJob, AIJobEvent
from app.shared.auth.models import AuthSession, User
from app.modules.candidates.models import Candidate
from app.modules.interviews.models import Interview
from app.modules.jobs.models import Job, JobVersion, JobManualUpdate
from app.modules.admin.company_documents.models import CompanyDocument

def delete_account(db, user):
    db.scalar(select(User).where(User.id == user.id).with_for_update())
    db.scalars(select(Job.id).where(Job.owner_id == user.id).order_by(Job.id).with_for_update()).all()
    job_ids = select(Job.id).where(Job.owner_id == user.id)
    candidate_ids = select(Candidate.id).where(or_(Candidate.user_id == user.id, Candidate.job_id.in_(job_ids)))
    ai_ids = select(AIJob.id).where(AIJob.owner_id == user.id)
    from app.shared.applications.models import JobApplication
    from app.shared.applications.service import schedule_application_cleanup
    from app.modules.jobs.publishing.models import JobPosting
    from app.modules.jobs.publishing.service import schedule_posting_cleanup
    from app.modules.cv_workspace.collection.service import schedule_job_cv_cleanup
    schedule_job_cv_cleanup(db, job_ids)
    schedule_application_cleanup(db, or_(JobApplication.user_id == user.id, JobApplication.job_id.in_(job_ids), JobApplication.candidate_id.in_(candidate_ids)))
    schedule_posting_cleanup(db, job_ids)
    db.execute(delete(JobPosting).where(JobPosting.job_id.in_(job_ids)))
    db.execute(delete(Interview).where(or_(Interview.candidate_id.in_(candidate_ids), Interview.job_id.in_(job_ids))))
    db.execute(delete(Candidate).where(Candidate.id.in_(candidate_ids)))
    db.execute(delete(JobVersion).where(JobVersion.job_id.in_(job_ids)))
    db.execute(delete(JobManualUpdate).where(JobManualUpdate.job_id.in_(job_ids)))
    db.execute(delete(Job).where(Job.owner_id == user.id))
    db.execute(delete(AIJobEvent).where(AIJobEvent.job_id.in_(ai_ids)))
    db.execute(delete(AIJob).where(AIJob.owner_id == user.id))
    db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    db.execute(update(CompanyDocument).where(CompanyDocument.uploaded_by == user.id).values(uploaded_by=None))
    role = user.role
    db.delete(user)
    db.commit()
    log_event("ACCOUNT", "account_deleted", role=role)
