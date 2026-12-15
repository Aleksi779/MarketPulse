from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.helpers import job_response
from app.core.config import settings
from app.core.security import get_current_user
from app.db.models import CollectionJob, MonitoringSource, User, utcnow
from app.db.session import get_db
from app.scheduler.service import scheduler_status

router = APIRouter(tags=["System"])


@router.get("/health")
async def health(db: AsyncSession = Depends(get_db)):
    database = "ok"
    try:
        await db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        database = "error"
    response = {
        "status": "ok" if database == "ok" else "degraded",
        "app": settings.app_name,
        "database": database,
        "scheduler": scheduler_status(),
        "ai_provider": "configured" if settings.gemini_api_key else "unavailable",
        "telegram": "configured" if settings.telegram_bot_token else "unavailable",
        "checked_at": utcnow(),
    }
    if database != "ok":
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=response)
    return response


@router.get("/health/detailed")
async def detailed_health(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    now = utcnow()
    source_count = int(await db.scalar(select(func.count()).select_from(MonitoringSource).where(MonitoringSource.user_id == user.id, MonitoringSource.source_type != "demo")) or 0)
    healthy = int(await db.scalar(select(func.count()).select_from(MonitoringSource).where(MonitoringSource.user_id == user.id, MonitoringSource.source_type != "demo", MonitoringSource.last_execution_status == "success")) or 0)
    failing = int(await db.scalar(select(func.count()).select_from(MonitoringSource).where(MonitoringSource.user_id == user.id, MonitoringSource.source_type != "demo", MonitoringSource.last_execution_status == "failed")) or 0)
    recent_errors = int(await db.scalar(select(func.count()).select_from(CollectionJob).join(MonitoringSource, CollectionJob.source_id == MonitoringSource.id).where(CollectionJob.user_id == user.id, MonitoringSource.source_type != "demo", CollectionJob.status == "failed", CollectionJob.started_at >= now - timedelta(days=7))) or 0)
    db_status = "ok"
    try:
        await db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        db_status = "error"
    return {
        "backend": "ok",
        "database": db_status,
        "scheduler": scheduler_status(),
        "collector": "ready" if source_count else "waiting_for_sources",
        "ai_provider": "configured" if settings.gemini_api_key else "unavailable",
        "telegram": "configured" if settings.telegram_bot_token and user.telegram_chat_id else "unavailable",
        "sources": {"total": source_count, "healthy": healthy, "failing": failing},
        "failed_jobs_7d": recent_errors,
        "checked_at": now,
    }


@router.get("/system/jobs")
async def system_jobs(
    job_status: str | None = None,
    source_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    query = select(CollectionJob, MonitoringSource.name).join(MonitoringSource, CollectionJob.source_id == MonitoringSource.id).where(CollectionJob.user_id == user.id, MonitoringSource.source_type != "demo")
    if job_status:
        query = query.where(CollectionJob.status == job_status)
    if source_id:
        query = query.where(CollectionJob.source_id == source_id)
    rows = (await db.execute(query.order_by(CollectionJob.started_at.desc()).limit(limit).offset(offset))).all()
    return {"items": [job_response(job, source_name) for job, source_name in rows], "limit": limit, "offset": offset}


@router.get("/system/logs")
async def system_logs(
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    rows = (await db.execute(
        select(CollectionJob, MonitoringSource.name)
        .join(MonitoringSource, CollectionJob.source_id == MonitoringSource.id)
        .where(CollectionJob.user_id == user.id, MonitoringSource.source_type != "demo", CollectionJob.status == "failed")
        .order_by(CollectionJob.started_at.desc())
        .limit(limit)
    )).all()
    return {"items": [job_response(job, source_name) for job, source_name in rows]}

