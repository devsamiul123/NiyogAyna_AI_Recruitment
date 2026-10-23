from fastapi import APIRouter, Depends

from app.modules.admin.diagrams import router as diagrams_router
from app.modules.admin.router import router as admin_router
from app.modules.admin.public_access import router as public_access_router
from app.modules.ai.router import router as ai_router
from app.modules.applications.router import public_router as application_links_router
from app.modules.applications.router import router as applications_router
from app.modules.assessments.router import router as assessments_router
from app.modules.auth.dependencies import require_interviewer
from app.modules.auth.router import router as auth_router
from app.modules.candidates.router import router as candidates_router
from app.modules.cvs.router import router as cvs_router
from app.modules.cvs.workflow_router import router as cv_workflow_router
from app.modules.cvs.transcript_generation_router import router as synthetic_interviews_router
from app.modules.documents.router import router as documents_router
from app.modules.interviews.identity import router as identity_router
from app.modules.interviews.access_router import router as interview_access_router
from app.modules.interviews.router import router as interviews_router
from app.modules.interviews.sessions import router as sessions_router
from app.modules.interviews.signaling import router as signaling_router
from app.modules.interviews.livekit import router as livekit_router
from app.modules.interviews.transcripts import router as transcript_router
from app.modules.invitations.router import router as invitations_router
from app.modules.jobs.generation_router import router as generation_router
from app.modules.jobs.router import router as jobs_router
from app.modules.post_interview.router import router as post_interview_router
from app.modules.publishing.router import router as publishing_router
from app.modules.reviews.router import router as reviews_router
from app.modules.scheduling.router import router as scheduling_router
from app.modules.screening.router import router as screening_router

interviewer_router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_interviewer)])
for feature_router in (
    generation_router, jobs_router, candidates_router, interviews_router, ai_router,
    cvs_router, cv_workflow_router, screening_router, invitations_router, post_interview_router,
    assessments_router, reviews_router, synthetic_interviews_router,
):
    interviewer_router.include_router(feature_router)

router = APIRouter()
for feature_router in (
    sessions_router, signaling_router, livekit_router, transcript_router, identity_router,
    interviewer_router, auth_router, admin_router, diagrams_router, documents_router,
    publishing_router, applications_router, application_links_router, scheduling_router,
):
    router.include_router(feature_router)
router.include_router(public_access_router)
router.include_router(interview_access_router)
