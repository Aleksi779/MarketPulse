from __future__ import annotations

from datetime import timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.helpers import job_response, mask_url, source_response
from app.collectors.base import CollectionError
from app.collectors.html_inspector import inspect_html_url
from app.collectors.registry import collector_for
from app.core.security import enforce_rate_limit, get_current_user
from app.core.secrets import decrypt_source_config, encrypt_source_config
from app.core.ssrf import UnsafeTarget, validate_public_url
from app.db.models import ChangeEvent, CollectionJob, MonitoringSource, Product, User, utcnow
from app.db.session import get_db
from app.schemas.monitoring import SourceCreate, SourceUpdate
from app.schemas.source_inspection import SourceInspectionRequest
from app.services.collection import enqueue_source_job, run_collection_job

router = APIRouter(prefix="/sources", tags=["Monitoring sources"])
MASK = "••••••"


async def owned_source(db: AsyncSession, user: User, source_id: str) -> MonitoringSource:
    source = await db.scalar(select(MonitoringSource).where(MonitoringSource.id == source_id, MonitoringSource.user_id == user.id))
    if source is None:
        raise HTTPException(status_code=404, detail="Source not found")
    return source


def merge_saved_secrets(existing: dict, incoming: dict) -> dict:
    result = dict(incoming or {})
    for group in ("headers", "query_params"):
        old_values = (existing or {}).get(group, {})
        new_values = result.get(group, {})
        if not isinstance(old_values, dict) or not isinstance(new_values, dict):
            continue
        for key, value in list(new_values.items()):
            if value == MASK and key in old_values:
                new_values[key] = old_values[key]
        result[group] = new_values
    return result


def merge_saved_url(existing: str, incoming: str) -> str:
    old = urlsplit(existing)
    new = urlsplit(incoming)
    if (old.scheme, old.netloc) != (new.scheme, new.netloc):
        safe_query = urlencode([(key, value) for key, value in parse_qsl(new.query, keep_blank_values=True) if value != MASK])
        return urlunsplit((new.scheme, new.netloc, new.path, safe_query, ""))
    previous = dict(parse_qsl(old.query, keep_blank_values=True))
    query = [(key, previous.get(key, value) if value == MASK else value) for key, value in parse_qsl(new.query, keep_blank_values=True)]
    return urlunsplit((new.scheme, new.netloc, new.path, urlencode(query), ""))


async def check_target(url: str, source_type: str) -> None:
    if source_type == "demo":
        return
    try:
        await validate_public_url(url)
    except UnsafeTarget as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("")
async def list_sources(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    active: bool | None = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    # Only expose a failure while it is the source's current result.
    # Historical failures remain available in the collection history.
    last_failed_id = (
        select(CollectionJob.id)
        .where(
            CollectionJob.source_id == MonitoringSource.id,
            CollectionJob.user_id == user.id,
            CollectionJob.status == "failed",
            MonitoringSource.last_execution_status == "failed",
        )
        .order_by(CollectionJob.started_at.desc(), CollectionJob.id.desc())
        .limit(1)
        .correlate(MonitoringSource)
        .scalar_subquery()
    )
    query = (
        select(MonitoringSource, CollectionJob)
        .outerjoin(CollectionJob, CollectionJob.id == last_failed_id)
        .where(MonitoringSource.user_id == user.id, MonitoringSource.source_type != "demo")
    )
    if active is not None:
        query = query.where(MonitoringSource.is_active.is_(active))
    rows = (await db.execute(query.order_by(MonitoringSource.created_at.desc()).limit(limit).offset(offset))).all()
    return {
        "items": [
            {**source_response(source), "last_failed_job": job_response(job, source.name) if job else None}
            for source, job in rows
        ],
        "limit": limit,
        "offset": offset,
    }


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_source(
    payload: SourceCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    url = str(payload.url)
    await check_target(url, payload.source_type)
    source = MonitoringSource(
        user_id=user.id,
        name=payload.name,
        url=url,
        source_type=payload.source_type,
        description=payload.description,
        configuration=encrypt_source_config(payload.configuration),
        monitoring_interval=payload.monitoring_interval,
        is_active=payload.is_active,
        last_execution_status="never",
        next_run_at=utcnow() if payload.is_active else None,
    )
    db.add(source)
    await db.commit()
    await db.refresh(source)
    return source_response(source)


@router.post("/inspect")
async def inspect_source(
    payload: SourceInspectionRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await enforce_rate_limit(request, f"source-inspect-{user.id}", limit=8, window_seconds=60)
    if payload.source_id:
        source = await owned_source(db, user, payload.source_id)
        if source.source_type != "html":
            raise HTTPException(status_code=422, detail="Automatic selector discovery is only available for HTML pages")
        existing_config = decrypt_source_config(source.configuration)
        configuration = merge_saved_secrets(existing_config, payload.configuration or existing_config)
        url = merge_saved_url(source.url, str(payload.url)) if payload.url else source.url
    else:
        url = str(payload.url)
        configuration = payload.configuration or {}
    try:
        result = await inspect_html_url(url, configuration)
    except CollectionError as exc:
        raise HTTPException(status_code=422, detail={
            "category": exc.category,
            "message": str(exc)[:500],
            "http_status_code": exc.status_code,
            "retries": exc.retries,
        }) from exc
    result["final_url"] = mask_url(result["final_url"])
    return result


@router.get("/{source_id}")
async def get_source(source_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    return source_response(await owned_source(db, user, source_id))


@router.put("/{source_id}")
async def update_source(
    source_id: str,
    payload: SourceUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    source = await owned_source(db, user, source_id)
    values = payload.model_dump(exclude_unset=True)
    if values.get("url") is not None:
        values["url"] = merge_saved_url(source.url, str(values["url"]))
    if "configuration" in values and values["configuration"] is not None:
        values["configuration"] = encrypt_source_config(merge_saved_secrets(source.configuration or {}, values["configuration"]))
    new_type = values.get("source_type", source.source_type)
    new_url = str(values.get("url", source.url))
    await check_target(new_url, new_type)
    for key, value in values.items():
        setattr(source, key, str(value) if key == "url" and value is not None else value)
    if source.is_active and ("monitoring_interval" in values or "is_active" in values):
        source.next_run_at = utcnow()
    elif not source.is_active:
        source.next_run_at = None
    await db.commit()
    await db.refresh(source)
    return source_response(source)


@router.delete("/{source_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_source(source_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    owned_id = await db.scalar(
        select(MonitoringSource.id).where(
            MonitoringSource.id == source_id,
            MonitoringSource.user_id == user.id,
        )
    )
    if owned_id is None:
        raise HTTPException(status_code=404, detail="Source not found")
    product_ids = select(Product.id).where(Product.source_id == owned_id)
    await db.execute(delete(ChangeEvent).where(
        or_(ChangeEvent.source_id == owned_id, ChangeEvent.product_id.in_(product_ids))
    ))
    await db.execute(delete(MonitoringSource).where(
        MonitoringSource.id == owned_id,
        MonitoringSource.user_id == user.id,
    ))
    await db.commit()
    return None


@router.post("/{source_id}/test")
async def test_source(source_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    source = await owned_source(db, user, source_id)
    try:
        from types import SimpleNamespace

        collector_source = SimpleNamespace(**{**source.__dict__, "configuration": decrypt_source_config(source.configuration)})
        result = await collector_for(source.source_type).collect(collector_source)
    except Exception as exc:
        category = getattr(exc, "category", type(exc).__name__)
        raise HTTPException(status_code=422, detail={
            "category": category,
            "message": str(exc)[:500],
            "http_status_code": getattr(exc, "status_code", None),
            "retries": getattr(exc, "retries", 0),
        }) from exc
    configuration_updated = False
    if result.configuration_update:
        saved_configuration = decrypt_source_config(source.configuration)
        saved_configuration.update(result.configuration_update)
        source.configuration = encrypt_source_config(saved_configuration)
        await db.commit()
        configuration_updated = True
    return {
        "ok": True,
        "configuration_updated": configuration_updated,
        "source_label": result.source_label,
        "http_status_code": result.http_status_code,
        "retries": result.retries,
        "records_found": len(result.records),
        "preview": [record.model_dump(mode="json", exclude={"description"}) for record in result.records[:5]],
    }


@router.post("/{source_id}/collect", status_code=status.HTTP_202_ACCEPTED)
async def collect_source(
    source_id: str,
    tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    source = await owned_source(db, user, source_id)
    try:
        job = await enqueue_source_job(db, source)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    tasks.add_task(run_collection_job, job.id)
    return job_response(job, source.name)


@router.get("/{source_id}/jobs")
async def source_jobs(
    source_id: str,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    source = await owned_source(db, user, source_id)
    jobs = list((await db.scalars(
        select(CollectionJob)
        .where(CollectionJob.source_id == source_id, CollectionJob.user_id == user.id)
        .order_by(CollectionJob.started_at.desc())
        .limit(limit)
        .offset(offset)
    )).all())
    return {"items": [job_response(job, source.name) for job in jobs], "limit": limit, "offset": offset}


@router.get("/{source_id}/jobs/{job_id}")
async def source_job(
    source_id: str,
    job_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    source = await owned_source(db, user, source_id)
    job = await db.scalar(select(CollectionJob).where(
        CollectionJob.id == job_id,
        CollectionJob.source_id == source_id,
        CollectionJob.user_id == user.id,
    ))
    if job is None:
        raise HTTPException(status_code=404, detail="Collection job not found")
    return job_response(job, source.name)

