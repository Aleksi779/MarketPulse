from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.router import api_router
from app.core.config import settings, validate_runtime_settings
from app.core.logging import configure_logging
from app.db.session import AsyncSessionLocal, engine, get_db
from app.scheduler.service import resume_pending_collection_jobs, start_scheduler, stop_scheduler

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging()
    validate_runtime_settings()
    try:
        await resume_pending_collection_jobs()
    except SQLAlchemyError:
        logger.exception("Could not resume pending collection jobs")
    start_scheduler()
    yield
    await stop_scheduler()
    await engine.dispose()


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="AI-powered market intelligence, public source monitoring, and change analysis.",
    openapi_url="/openapi.json",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
)


@app.middleware("http")
async def request_context(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID", "")
    if not request_id or len(request_id) > 80:
        request_id = str(uuid4())
    request.state.request_id = request_id
    started = time.monotonic()
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["X-Frame-Options"] = "DENY"
    logger.info(
        "HTTP request completed",
        extra={"request_id": request_id, "duration_ms": int((time.monotonic() - started) * 1000), "status_code": response.status_code},
    )
    return response


@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception):
    logger.exception("Unhandled API error", extra={"request_id": getattr(request.state, "request_id", None)})
    return JSONResponse(
        status_code=500,
        content={"error": {"code": "internal_error", "message": "An unexpected error occurred."}, "request_id": getattr(request.state, "request_id", None)},
    )


@app.get("/", tags=["System"])
async def root():
    return {"name": settings.app_name, "version": "1.0.0", "docs": "/docs", "api": "/api/v1"}


@app.get("/health", tags=["System"])
async def root_health(db: AsyncSession = Depends(get_db)):
    try:
        await db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return JSONResponse(status_code=503, content={"status": "degraded", "database": "error"})
    from app.scheduler.service import scheduler_status

    return {"status": "ok", "database": "ok", "scheduler": scheduler_status(), "ai_provider": "configured" if settings.gemini_api_key else "unavailable"}


app.include_router(api_router)

