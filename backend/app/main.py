from contextlib import asynccontextmanager
from typing import Annotated
from time import perf_counter
from uuid import uuid4

from fastapi import Depends, FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.router import router
from app.db.session import engine, get_db
from app.modules.auth.router import router as auth_router
from app.modules.admin.router import router as admin_router
from app.modules.admin.diagrams import router as diagrams_router
from app.core.logging import log_event, setup_logging
from app.modules.documents.router import router as documents_router
from app.modules.documents.body_limit import DocumentBodyLimit
from app.modules.publishing.router import router as publishing_router
from app.modules.applications.router import router as applications_router, public_router as application_links_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    log_event("SYSTEM", "api_started")
    yield
    log_event("SYSTEM", "api_stopped")
    engine.dispose()


app = FastAPI(title="NiyogAyna API", version="0.1.0", lifespan=lifespan)
from app.modules.interviews.sessions import router as sessions_router
app.include_router(sessions_router)
from app.modules.interviews.signaling import router as signaling_router
app.include_router(signaling_router)
from app.modules.interviews.transcripts import router as transcript_router
app.include_router(transcript_router)
from app.modules.interviews.identity import router as identity_router
app.include_router(identity_router)
app.include_router(router)
app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(diagrams_router)
app.include_router(documents_router)
app.include_router(publishing_router)
app.include_router(applications_router)
app.include_router(application_links_router)
from app.modules.scheduling.router import router as scheduling_router
app.include_router(scheduling_router)
app.add_middleware(DocumentBodyLimit)

@app.middleware("http")
async def private_api_responses(request, call_next):
    request_id = str(uuid4())
    started = perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        log_event("HTTP", "request_failed", request_id=request_id, method=request.method,
                  route=getattr(request.scope.get("route"), "path", "unmatched"), error_code="internal")
        raise
    response.headers["X-Request-ID"] = request_id
    log_event("HTTP", "request_complete", request_id=request_id, method=request.method,
              route=getattr(request.scope.get("route"), "path", "unmatched"), status=response.status_code,
              duration_ms=round((perf_counter() - started) * 1000))
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    errors = [{"field": ".".join(map(str, error["loc"])), "message": error["msg"]} for error in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": errors})


@app.exception_handler(IntegrityError)
async def integrity_error(request, exc):
    return JSONResponse(status_code=409, content={"detail": "Record conflicts with existing or related data"})


@app.exception_handler(SQLAlchemyError)
async def database_error(request, exc):
    return JSONResponse(status_code=503, content={"detail": "Database temporarily unavailable"})


@app.get("/health/live", tags=["Health"])
def live():
    return {"status": "ok"}


@app.get("/health/ready", tags=["Health"])
def ready(db: Annotated[Session, Depends(get_db)]):
    db.execute(text("SELECT 1"))
    return {"status": "ready"}
