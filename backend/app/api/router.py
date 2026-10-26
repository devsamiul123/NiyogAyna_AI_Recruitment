from fastapi import APIRouter, Depends

from app.modules.admin.workflow_diagrams.router import router as workflow_diagrams_router
from app.modules.admin.accounts.router import router as accounts_router
from app.modules.admin.processing_limits.router import router as processing_limits_router
from app.modules.admin.public_access.router import router as public_access_router
from app.shared.ai.router import router as ai_router
from app.modules.candidate_portal.router import public_router as application_links_router
from app.modules.candidate_portal.router import router as applications_router
from app.modules.analysis_reports.assessments.router import router as assessments_router
from app.shared.auth.dependencies import require_interviewer
from app.shared.auth.router import router as auth_router
from app.modules.candidates.router import router as candidates_router
from app.modules.cv_workspace.collection.router import router as cv_collection_router
from app.modules.cv_workspace.workflow.router import router as cv_workflow_router
from app.modules.interviews.synthetic.router import router as synthetic_interviews_router
from app.modules.admin.company_documents.router import router as documents_router
from app.modules.interviews.room.identity import router as identity_router
from app.modules.interviews.room.access_router import router as interview_access_router
from app.modules.interviews.schedule.legacy_router import router as interviews_router
from app.modules.interviews.schedule.router import router as sessions_router
from app.modules.interviews.room.signaling import router as signaling_router
from app.modules.interviews.room.livekit import router as livekit_router
from app.modules.interviews.room.transcripts import router as transcript_router
from app.modules.interviews.schedule.invitations.router import router as invitations_router
from app.modules.jobs.generation.router import router as generation_router
from app.modules.jobs.router import router as jobs_router
from app.modules.jobs.feasibility.router import router as feasibility_router
from app.modules.analysis_reports.analysis.router import router as interview_analysis_router
from app.modules.jobs.publishing.router import router as publishing_router
from app.modules.jobs.workspace.router import router as job_workspace_router
from app.modules.analysis_reports.batches.router import router as interview_reviews_router
from app.modules.admin.office_calendar.router import router as office_calendar_router
from app.modules.cv_workspace.screening.router import router as screening_router

def mount_workspace(target, feature, prefix, legacy_prefix):
    target.include_router(feature, prefix="/api/v1" + prefix)
    target.include_router(feature, prefix="/api/v1" + legacy_prefix, include_in_schema=False)


interviewer_router = APIRouter(dependencies=[Depends(require_interviewer)])
for feature in (generation_router, jobs_router, job_workspace_router, feasibility_router, candidates_router, ai_router):
    interviewer_router.include_router(feature, prefix="/api/v1")
for feature, prefix, legacy in (
    (cv_collection_router, "/cv-workspace", "/cvs"),
    (cv_workflow_router, "/cv-workspace/workflows", "/cv-workflows"),
    (screening_router, "/cv-workspace/screening", "/screening"),
    (invitations_router, "/interviews/invitations", "/invitations"),
    (interview_analysis_router, "/analysis-reports/interviews", "/post-interview"),
    (assessments_router, "/analysis-reports/assessments", "/assessments"),
    (interview_reviews_router, "/analysis-reports", "/reviews"),
    (synthetic_interviews_router, "/interviews/synthetic", "/cvs"),
):
    mount_workspace(interviewer_router, feature, prefix, legacy)

router = APIRouter()
for feature in (sessions_router, signaling_router, livekit_router, transcript_router, identity_router, interview_access_router):
    mount_workspace(router, feature, "/interviews/sessions", "/interview-sessions")
for feature, prefix, legacy in (
    (workflow_diagrams_router, "/admin/workflow-diagrams", "/admin/diagrams"),
    (office_calendar_router, "/office-calendar", "/scheduling"),
):
    mount_workspace(router, feature, prefix, legacy)
for feature in (
    interviewer_router, auth_router, accounts_router, processing_limits_router, documents_router, publishing_router,
    applications_router, application_links_router, public_access_router,
):
    router.include_router(feature)
router.include_router(interviews_router, prefix="/api/v1", dependencies=[Depends(require_interviewer)], include_in_schema=False)
