from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.provider import AIOutputError, AIUnavailable
from app.ai.service import answer_workspace_question, generate_report
from app.core.security import get_current_user
from app.db.models import AIReport, MonitoringSource, User
from app.db.session import get_db
from app.schemas.ai import ChatRequest, ChatResponse
from app.schemas.monitoring import ReportRequest, ReportResponse

router = APIRouter(prefix="/ai", tags=["AI intelligence"])


@router.post("/chat", response_model=ChatResponse)
async def chat(payload: ChatRequest, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    try:
        turns = [turn.model_dump() for turn in payload.history]
        answer, products_used, events_used = await answer_workspace_question(db, user.id, payload.message, turns)
        from app.core.config import settings

        return ChatResponse(answer=answer, model=settings.gemini_model, products_used=products_used, events_used=events_used)
    except AIUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AIOutputError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/reports/generate", response_model=ReportResponse, status_code=201)
async def create_report(payload: ReportRequest, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    try:
        return await generate_report(db, user.id, payload.period_days)
    except AIUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AIOutputError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/reports")
async def list_reports(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    demo_source_names = set((await db.scalars(
        select(MonitoringSource.name).where(MonitoringSource.user_id == user.id, MonitoringSource.source_type == "demo")
    )).all())
    reports = list((await db.scalars(
        select(AIReport).where(AIReport.user_id == user.id, AIReport.is_demo.is_(False))
        .order_by(AIReport.created_at.desc()).limit(100)
    )).all())
    reports = [report for report in reports if not demo_source_names.intersection(report.data_sources or [])]
    reports = reports[offset:offset + limit]
    return {"items": [ReportResponse.model_validate(report) for report in reports], "limit": limit, "offset": offset}


@router.get("/reports/{report_id}", response_model=ReportResponse)
async def get_report(report_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    report = await db.scalar(select(AIReport).where(AIReport.id == report_id, AIReport.user_id == user.id, AIReport.is_demo.is_(False)))
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found")
    demo_source = await db.scalar(select(MonitoringSource.id).where(
        MonitoringSource.user_id == user.id,
        MonitoringSource.source_type == "demo",
        MonitoringSource.name.in_(report.data_sources or [""]),
    ).limit(1))
    if demo_source:
        raise HTTPException(status_code=404, detail="Report not found")
    return report

