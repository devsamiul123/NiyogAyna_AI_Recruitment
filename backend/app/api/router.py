from fastapi import APIRouter

from app.modules.candidates.router import router as candidates_router
from app.modules.interviews.router import router as interviews_router
from app.modules.jobs.router import router as jobs_router

router = APIRouter(prefix="/api/v1")
router.include_router(jobs_router)
router.include_router(candidates_router)
router.include_router(interviews_router)
