from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.provider import AIOutputError, AIUnavailable
from app.ai.service import analyze_event
from app.api.v1.helpers import event_response
from app.core.security import get_current_user
from app.db.models import ChangeEvent, MonitoringSource, Product, User, utcnow
from app.db.session import get_db

router = APIRouter(prefix="/events", tags=["Change events"])


@router.get("")
async def list_events(
    event_type: str | None = None,
    severity: str | None = None,
    product_id: str | None = None,
    source_id: str | None = None,
    days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    query = select(ChangeEvent, Product.name, MonitoringSource.name).outerjoin(Product, ChangeEvent.product_id == Product.id).outerjoin(MonitoringSource, ChangeEvent.source_id == MonitoringSource.id).where(
        ChangeEvent.user_id == user.id,
        ChangeEvent.is_demo.is_(False),
        ChangeEvent.created_at >= utcnow() - timedelta(days=days),
    )
    if event_type:
        query = query.where(ChangeEvent.event_type == event_type)
    if severity:
        query = query.where(ChangeEvent.severity == severity)
    if product_id:
        query = query.where(ChangeEvent.product_id == product_id)
    if source_id:
        query = query.where(ChangeEvent.source_id == source_id)
    rows = (await db.execute(query.order_by(ChangeEvent.created_at.desc()).limit(limit).offset(offset))).all()
    return {"items": [event_response(event, product_name, source_name) for event, product_name, source_name in rows], "days": days, "limit": limit, "offset": offset}


@router.get("/{event_id}")
async def get_event(event_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    row = (await db.execute(
        select(ChangeEvent, Product.name, MonitoringSource.name)
        .outerjoin(Product, ChangeEvent.product_id == Product.id)
        .outerjoin(MonitoringSource, ChangeEvent.source_id == MonitoringSource.id)
        .where(ChangeEvent.id == event_id, ChangeEvent.user_id == user.id, ChangeEvent.is_demo.is_(False))
    )).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Event not found")
    return event_response(*row)


@router.post("/{event_id}/analyze")
async def analyze(event_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    event = await db.scalar(select(ChangeEvent).where(ChangeEvent.id == event_id, ChangeEvent.user_id == user.id, ChangeEvent.is_demo.is_(False)))
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")
    try:
        await analyze_event(db, event)
    except AIUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AIOutputError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    refreshed = (await db.execute(
        select(ChangeEvent, Product.name, MonitoringSource.name)
        .outerjoin(Product, ChangeEvent.product_id == Product.id)
        .outerjoin(MonitoringSource, ChangeEvent.source_id == MonitoringSource.id)
        .where(ChangeEvent.id == event.id, ChangeEvent.user_id == user.id, ChangeEvent.is_demo.is_(False))
    )).first()
    return event_response(*refreshed)

