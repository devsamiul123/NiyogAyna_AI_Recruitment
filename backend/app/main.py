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
from app.api.body_limit import DocumentBodyLimit
from app.db.session import engine, get_db
from app.core.logging import log_event, setup_logging
from app.integrations.cloudflare_tunnel import QuickTunnel


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    app.state.quick_tunnel = QuickTunnel()
    log_event("SYSTEM", "api_started")
    yield
    await app.state.quick_tunnel.stop()
    log_event("SYSTEM", "api_stopped")
    engine.dispose()


app = FastAPI(title="NiyogAyna API", version="0.1.0", lifespan=lifespan)
app.include_router(router)
app.add_middleware(DocumentBodyLimit)

@app.middleware("http")
async def private_api_responses(request, call_next):
    request_id = str(uuid4())
    started = perf_counter()
    try:
        response = await call_next(request)
    except Exception as error:
        log_event("HTTP", "request_failed", request_id=request_id, method=request.method,
                  route=getattr(request.scope.get("route"), "path", "unmatched"), error_code="internal", error_type=type(error).__name__)
        response = JSONResponse(status_code=500, content={"detail": "Request could not be completed; retry or contact the administrator"})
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
