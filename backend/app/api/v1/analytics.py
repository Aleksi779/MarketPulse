from __future__ import annotations

import csv
import io
from datetime import timedelta

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.helpers import event_response
from app.core.security import get_current_user
from app.db.models import ChangeEvent, CollectionJob, MonitoringSource, Product, ProductSnapshot, User, utcnow
from app.db.session import get_db

router = APIRouter(prefix="/analytics", tags=["Analytics"])


async def _count(db: AsyncSession, statement) -> int:
    return int(await db.scalar(statement) or 0)


@router.get("/overview")
async def overview(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    now = utcnow()
    month_ago = now - timedelta(days=30)
    active_sources = await _count(db, select(func.count()).select_from(MonitoringSource).where(MonitoringSource.user_id == user.id, MonitoringSource.is_active.is_(True), MonitoringSource.source_type != "demo"))
    monitored_products = await _count(db, select(func.count()).select_from(Product).where(Product.user_id == user.id, Product.is_active.is_(True), Product.is_demo.is_(False)))
    changes_30d = await _count(db, select(func.count()).select_from(ChangeEvent).where(ChangeEvent.user_id == user.id, ChangeEvent.is_demo.is_(False), ChangeEvent.created_at >= month_ago))
    real_jobs = select(CollectionJob.id).join(MonitoringSource, CollectionJob.source_id == MonitoringSource.id).where(CollectionJob.user_id == user.id, MonitoringSource.source_type != "demo", CollectionJob.started_at >= month_ago)
    total_jobs = await _count(db, select(func.count()).select_from(real_jobs.subquery()))
    successful_jobs = await _count(db, select(func.count()).select_from(CollectionJob).join(MonitoringSource, CollectionJob.source_id == MonitoringSource.id).where(CollectionJob.user_id == user.id, MonitoringSource.source_type != "demo", CollectionJob.status == "succeeded", CollectionJob.started_at >= month_ago))
    failed_jobs = await _count(db, select(func.count()).select_from(CollectionJob).join(MonitoringSource, CollectionJob.source_id == MonitoringSource.id).where(CollectionJob.user_id == user.id, MonitoringSource.source_type != "demo", CollectionJob.status == "failed", CollectionJob.started_at >= month_ago))
    success_rate = round(successful_jobs / total_jobs * 100, 1) if total_jobs else 0.0
    events = list((await db.execute(
        select(ChangeEvent, Product.name, MonitoringSource.name)
        .outerjoin(Product, ChangeEvent.product_id == Product.id)
        .outerjoin(MonitoringSource, ChangeEvent.source_id == MonitoringSource.id)
        .where(ChangeEvent.user_id == user.id, ChangeEvent.is_demo.is_(False))
        .order_by(ChangeEvent.created_at.desc())
        .limit(8)
    )).all())
    jobs = list((await db.execute(
        select(CollectionJob, MonitoringSource.name)
        .join(MonitoringSource, CollectionJob.source_id == MonitoringSource.id)
        .where(CollectionJob.user_id == user.id, MonitoringSource.source_type != "demo")
        .order_by(CollectionJob.started_at.desc())
        .limit(6)
    )).all())
    return {
        "generated_at": now,
        "period_days": 30,
        "kpis": {
            "active_sources": active_sources,
            "monitored_products": monitored_products,
            "detected_changes": changes_30d,
            "collection_success_rate": success_rate,
            "successful_jobs": successful_jobs,
            "failed_jobs": failed_jobs,
        },
        "recent_events": [event_response(event, product_name, source_name) for event, product_name, source_name in events],
        "recent_jobs": [
            {"id": job.id, "source_id": job.source_id, "source_name": source_name, "status": job.status, "started_at": job.started_at, "duration_ms": job.duration_ms, "records_collected": job.records_collected, "error_category": job.error_category}
            for job, source_name in jobs
        ],
    }


@router.get("/price-movements")
async def price_movements(
    days: int = Query(default=30, ge=1, le=365),
    product_id: str | None = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    cutoff = utcnow() - timedelta(days=days)
    query = select(ProductSnapshot, Product.name).join(Product, ProductSnapshot.product_id == Product.id).where(
        Product.user_id == user.id,
        ProductSnapshot.collected_at >= cutoff,
        ProductSnapshot.price.is_not(None),
        Product.is_demo.is_(False),
        ProductSnapshot.is_demo.is_(False),
    )
    if product_id:
        query = query.where(Product.id == product_id)
    rows = (await db.execute(query.order_by(Product.name.asc(), ProductSnapshot.collected_at.asc()).limit(5000))).all()
    grouped: dict[str, dict] = {}
    for snapshot, product_name in rows:
        item = grouped.setdefault(snapshot.product_id, {"product_id": snapshot.product_id, "product_name": product_name, "currency": snapshot.currency, "is_demo": snapshot.is_demo, "points": []})
        item["points"].append({"date": snapshot.collected_at, "price": snapshot.price})
    return {"days": days, "items": list(grouped.values())}


@router.get("/source-performance")
async def source_performance(
    days: int = Query(default=30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    cutoff = utcnow() - timedelta(days=days)
    rows = (await db.execute(
        select(MonitoringSource, func.count(CollectionJob.id), func.sum(case((CollectionJob.status == "succeeded", 1), else_=0)), func.sum(case((CollectionJob.status == "failed", 1), else_=0)), func.avg(CollectionJob.duration_ms))
        .outerjoin(CollectionJob, (CollectionJob.source_id == MonitoringSource.id) & (CollectionJob.started_at >= cutoff))
        .where(MonitoringSource.user_id == user.id, MonitoringSource.source_type != "demo")
        .group_by(MonitoringSource.id)
        .order_by(MonitoringSource.created_at.desc())
    )).all()
    items = []
    for source, total, successes, failures, average_ms in rows:
        total = int(total or 0)
        success_count = int(successes or 0)
        items.append({
            "source_id": source.id,
            "source_name": source.name,
            "source_type": source.source_type,
            "is_demo": source.source_type == "demo",
            "last_execution_status": source.last_execution_status,
            "last_checked_at": source.last_checked_at,
            "jobs": total,
            "successful_jobs": success_count,
            "failed_jobs": int(failures or 0),
            "success_rate": round(success_count / total * 100, 1) if total else 0,
            "average_duration_ms": round(float(average_ms), 1) if average_ms else None,
        })
    return {"days": days, "items": items}


@router.get("/report.csv")
async def export_csv(days: int = Query(default=30, ge=1, le=365), db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    cutoff = utcnow() - timedelta(days=days)
    rows = (await db.execute(
        select(ChangeEvent, Product.name, MonitoringSource.name)
        .outerjoin(Product, ChangeEvent.product_id == Product.id)
        .outerjoin(MonitoringSource, ChangeEvent.source_id == MonitoringSource.id)
        .where(ChangeEvent.user_id == user.id, ChangeEvent.is_demo.is_(False), ChangeEvent.created_at >= cutoff)
        .order_by(ChangeEvent.created_at.desc())
        .limit(10000)
    )).all()
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["event_id", "created_at_utc", "event_type", "severity", "product", "source", "previous_value", "new_value", "percentage_change", "is_simulated"])
    for event, product_name, source_name in rows:
        cells = [event.id, event.created_at.isoformat(), event.event_type, event.severity, product_name or "", source_name or "", str(event.previous_value or ""), str(event.new_value or ""), str(event.percentage_change or ""), "yes" if event.is_demo else "no"]
        writer.writerow([f"'{cell}" if str(cell).startswith(("=", "+", "-", "@")) else cell for cell in cells])
    output.seek(0)
    return StreamingResponse(iter([output.getvalue()]), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f"attachment; filename=marketpulse-events-{days}d.csv"})

