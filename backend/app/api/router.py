from fastapi import APIRouter, Depends

from app.modules.auth.dependencies import require_interviewer
from app.modules.candidates.router import router as candidates_router
from app.modules.interviews.router import router as interviews_router
from app.modules.jobs.router import router as jobs_router
from app.modules.jobs.generation_router import router as generation_router
from app.modules.ai.router import router as ai_router

router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_interviewer)])
router.include_router(generation_router)
router.include_router(jobs_router)
router.include_router(candidates_router)
router.include_router(interviews_router)
router.include_router(ai_router)
from app.modules.cvs.router import router as cvs_router
router.include_router(cvs_router)

from app.modules.screening.router import router as screening_router
router.include_router(screening_router)

from app.modules.invitations.router import router as invitations_router
router.include_router(invitations_router)
from app.modules.post_interview.router import router as post_interview_router
router.include_router(post_interview_router)
from app.modules.assessments.router import router as assessments_router
router.include_router(assessments_router)
from app.modules.reviews.router import router as reviews_router
router.include_router(reviews_router)
from app.modules.cvs.transcript_generation_router import router as synthetic_interviews_router
router.include_router(synthetic_interviews_router)
