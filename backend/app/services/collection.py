from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select

from app.collectors.base import CollectionError, NormalizedRecord
from app.collectors.registry import collector_for
from app.db.models import (
    ChangeEvent,
    CollectionJob,
    MonitoringSource,
    Product,
    ProductSnapshot,
    User,
    utcnow,
)
from app.db.session import AsyncSessionLocal
from app.core.secrets import decrypt_source_config
from app.core.secrets import encrypt_source_config
from app.core.ssrf import UnsafeTarget, validate_public_url
from app.services.change_detection import event_fingerprint, percentage_change, price_severity
from app.services.notifications import deliver_telegram_notifications, queue_event_notifications

logger = logging.getLogger(__name__)
_source_locks: dict[str, asyncio.Lock] = {}


async def enqueue_source_job(db, source: MonitoringSource) -> CollectionJob:
    running = await db.scalar(select(CollectionJob.id).where(
        CollectionJob.source_id == source.id,
        CollectionJob.status.in_(["queued", "running"]),
    ).limit(1))
    if running:
        raise ValueError("A collection job for this source is already queued or running")
    job = CollectionJob(user_id=source.user_id, source_id=source.id, status="queued", started_at=utcnow())
    source.next_run_at = utcnow() + timedelta(minutes=source.monitoring_interval)
    db.add(job)
    await db.commit()
    await db.refresh(job)
    return job


async def _add_event(db, *, user_id, source, job_id, product, event_type, title, previous, current, percentage=None, severity="low") -> tuple[ChangeEvent | None, list[str]]:
    fingerprint = event_fingerprint(
        product.id if product else None, source.id if source else None,
        event_type, previous, current,
        occurrence=job_id if event_type == "price_changed" else None,
    )
    existing = await db.scalar(select(ChangeEvent.id).where(ChangeEvent.fingerprint == fingerprint))
    if existing:
        return None, []
    event = ChangeEvent(
        user_id=user_id,
        product_id=product.id if product else None,
        source_id=source.id if source else None,
        job_id=job_id,
        event_type=event_type,
        title=title,
        previous_value=previous,
        new_value=current,
        percentage_change=percentage,
        severity=severity,
        ai_status="pending" if not (source and source.source_type == "demo") else "pending",
        fingerprint=fingerprint,
        is_demo=bool(source and source.source_type == "demo"),
    )
    db.add(event)
    await db.flush()
    notification_ids = await queue_event_notifications(db, event)
    return event, notification_ids


async def _capture_record(db, source: MonitoringSource, job: CollectionJob, record: NormalizedRecord, collected_at: datetime) -> tuple[list[str], int]:
    url = str(record.url)
    if source.source_type != "demo":
        try:
            await validate_public_url(url)
            if record.image_url:
                await validate_public_url(record.image_url)
        except UnsafeTarget as exc:
            raise CollectionError(f"Collected product URL was rejected: {exc}", "unsafe_product_url") from exc
    product = await db.scalar(select(Product).where(Product.source_id == source.id, Product.product_url == url).with_for_update())
    # Older versions archived deleted products instead of removing them. If one
    # reappears in a later scrape, restore it rather than silently skipping it.
    reactivated = product is not None and not product.is_active
    created = product is None or reactivated
    if created:
        if reactivated:
            product.is_active = True
        else:
            product = Product(
                user_id=source.user_id,
                source_id=source.id,
                name=record.product_name,
                description=record.description,
                brand=record.brand,
                category=record.category,
                product_url=url,
                image_url=record.image_url,
                current_price=record.price,
                currency=record.currency,
                availability=record.availability,
                source_published_at=record.source_date,
                source_position=record.source_position,
                is_demo=source.source_type == "demo",
                last_checked_at=collected_at,
            )
            db.add(product)
            await db.flush()

    previous_snapshot = await db.scalar(
        select(ProductSnapshot)
        .where(ProductSnapshot.product_id == product.id)
        .order_by(ProductSnapshot.collected_at.desc())
        .limit(1)
        .with_for_update()
    )
    notifications: list[str] = []
    if created:
        _, ids = await _add_event(
            db,
            user_id=source.user_id,
            source=source,
            job_id=job.id,
            product=product,
            event_type="new_product",
            title=f"New monitored item: {record.product_name}",
            previous=None,
            current={"price": str(record.price) if record.price is not None else None, "currency": record.currency, "availability": record.availability},
            severity="low",
        )
        notifications.extend(ids)
    elif previous_snapshot:
        price_snapshot = previous_snapshot
        if price_snapshot.price is None and record.price is not None:
            price_snapshot = await db.scalar(
                select(ProductSnapshot)
                .where(ProductSnapshot.product_id == product.id, ProductSnapshot.price.is_not(None))
                .order_by(ProductSnapshot.collected_at.desc())
                .limit(1)
            )
        old_price = price_snapshot.price if price_snapshot else None
        if old_price is not None and record.price is not None and old_price != record.price:
            pct = percentage_change(old_price, record.price)
            _, ids = await _add_event(
                db,
                user_id=source.user_id,
                source=source,
                job_id=job.id,
                product=product,
                event_type="price_changed",
                title=f"ფასი შეიცვალა: {record.product_name}",
                previous={"price": str(old_price), "currency": price_snapshot.currency},
                current={"price": str(record.price), "currency": record.currency},
                percentage=pct,
                severity=price_severity(pct),
            )
            notifications.extend(ids)
        if record.availability != "unknown" and previous_snapshot.availability != record.availability:
            severity = "high" if record.availability == "out_of_stock" else "medium"
            _, ids = await _add_event(
                db,
                user_id=source.user_id,
                source=source,
                job_id=job.id,
                product=product,
                event_type="availability_changed",
                title=f"ხელმისაწვდომობა შეიცვალა: {record.product_name}",
                previous=previous_snapshot.availability,
                current=record.availability,
                severity=severity,
            )
            notifications.extend(ids)
        product_changes = {}
        for key, before, after in (
            ("name", previous_snapshot.product_name, record.product_name),
            ("description", previous_snapshot.description, record.description),
            ("brand", previous_snapshot.brand, record.brand),
            ("category", previous_snapshot.category, record.category or ""),
            ("product_url", previous_snapshot.url, url),
            ("image_url", previous_snapshot.image_url, record.image_url),
            ("source_published_at", previous_snapshot.source_published_at.isoformat() if previous_snapshot.source_published_at else None, record.source_date.isoformat() if record.source_date else None),
            ("source_position", previous_snapshot.source_position, record.source_position),
            ("currency", previous_snapshot.currency, record.currency),
        ):
            if before != after and (before is not None or after is not None):
                product_changes[key] = {"previous": before, "current": after}
        if product_changes:
            _, ids = await _add_event(
                db,
                user_id=source.user_id,
                source=source,
                job_id=job.id,
                product=product,
                event_type="product_changed",
                title=f"პროდუქტის ინფორმაცია შეიცვალა: {record.product_name}",
                previous={key: value["previous"] for key, value in product_changes.items()},
                current={key: value["current"] for key, value in product_changes.items()},
                severity="low",
            )
            notifications.extend(ids)

    snapshot = ProductSnapshot(
        product_id=product.id,
        source_id=source.id,
        price=record.price,
        currency=record.currency,
        availability=record.availability,
        product_name=record.product_name,
        description=record.description,
        brand=record.brand,
        category=record.category or "",
        source_published_at=record.source_date,
        source_position=record.source_position,
        url=url,
        image_url=record.image_url,
        collected_at=collected_at,
        is_demo=source.source_type == "demo",
    )
    db.add(snapshot)
    product.name = record.product_name
    product.description = record.description or product.description
    product.brand = record.brand or product.brand
    product.category = record.category or ""
    product.image_url = record.image_url or product.image_url
    # Keep the displayed value aligned with the latest observation; don't show an old
    # price as current when the parser no longer finds a price on the source page.
    product.current_price = record.price
    product.currency = record.currency or product.currency
    product.availability = record.availability if record.availability != "unknown" else product.availability
    product.source_published_at = record.source_date
    product.source_position = record.source_position
    product.last_checked_at = collected_at
    product.updated_at = collected_at
    return notifications, 1


async def _fail_job(job_id: str, category: str, message: str, status_code: int | None = None, retries: int = 0, started_monotonic: float | None = None) -> None:
    notification_ids: list[str] = []
    async with AsyncSessionLocal() as db:
        job = await db.get(CollectionJob, job_id)
        if not job:
            return
        source = await db.get(MonitoringSource, job.source_id)
        previous_status = source.last_execution_status if source else "unknown"
        if source:
            source.last_checked_at = utcnow()
            source.last_execution_status = "failed"
        job.status = "failed"
        job.finished_at = utcnow()
        job.duration_ms = int((time.monotonic() - started_monotonic) * 1000) if started_monotonic else None
        job.http_status_code = status_code
        job.retries = retries
        job.error_category = category[:80]
        job.error_message = message[:1000]
        if source and previous_status != "failed":
            event, ids = await _add_event(
                db,
                user_id=source.user_id,
                source=source,
                job_id=job.id,
                product=None,
                event_type="source_failure",
                title=f"წყაროს შემოწმება ვერ შესრულდა: {source.name}",
                previous=previous_status,
                  current={"status": "failed", "category": category, "job_id": job.id},
                severity="high",
            )
            if event:
                notification_ids.extend(ids)
        await db.commit()
    if notification_ids:
        await deliver_telegram_notifications(notification_ids)


async def run_collection_job(job_id: str) -> None:
    started_monotonic = time.monotonic()
    async with AsyncSessionLocal() as db:
        job = await db.get(CollectionJob, job_id)
        if not job or job.status not in {"queued", "running"}:
            return
        source_id = job.source_id
    lock = _source_locks.setdefault(source_id, asyncio.Lock())
    if lock.locked():
        async with AsyncSessionLocal() as db:
            job = await db.get(CollectionJob, job_id)
            if job:
                job.status = "skipped"
                job.finished_at = utcnow()
                job.error_category = "overlapping_job"
                job.error_message = "Another collection for this source is already running"
                await db.commit()
        return

    async with lock:
        async with AsyncSessionLocal() as db:
            job = await db.get(CollectionJob, job_id)
            source = await db.get(MonitoringSource, source_id)
            if not job or not source or job.status not in {"queued", "running"}:
                return
            job.status = "running"
            job.started_at = utcnow()
            await db.commit()
            source_type = source.source_type
            source_user_id = source.user_id
            source_url = source.url
            # A detached lightweight object keeps collector input independent of a DB connection.
            from types import SimpleNamespace

            source_snapshot = SimpleNamespace(
                id=source.id,
                user_id=source.user_id,
                source_type=source.source_type,
                url=source.url,
                configuration=decrypt_source_config(source.configuration),
                name=source.name,
                monitoring_interval=source.monitoring_interval,
            )
            previous_status = source.last_execution_status
        try:
            collected = await collector_for(source_type).collect(source_snapshot)
            notification_ids: list[str] = []
            now = utcnow()
            seen: set[str] = set()
            async with AsyncSessionLocal() as db:
                job = await db.get(CollectionJob, job_id)
                source = await db.get(MonitoringSource, source_id)
                if not job or not source:
                    return
                if collected.configuration_update:
                    saved_configuration = decrypt_source_config(source.configuration)
                    saved_configuration.update(collected.configuration_update)
                    source.configuration = encrypt_source_config(saved_configuration)
                for record in collected.records:
                    url = str(record.url)
                    if url in seen:
                        continue
                    seen.add(url)
                    ids, _ = await _capture_record(db, source, job, record, now)
                    notification_ids.extend(ids)
                if previous_status == "failed":
                    event, ids = await _add_event(
                        db,
                        user_id=source.user_id,
                        source=source,
                        job_id=job.id,
                        product=None,
                        event_type="source_recovered",
                        title=f"წყარო აღდგა: {source.name}",
                        previous="failed",
                          current={"status": "success", "job_id": job.id},
                        severity="medium",
                    )
                    if event:
                        notification_ids.extend(ids)
                source.last_checked_at = now
                source.last_success_at = now
                source.last_execution_status = "success"
                source.next_run_at = now + timedelta(minutes=source.monitoring_interval)
                job.status = "succeeded"
                job.finished_at = now
                job.duration_ms = int((time.monotonic() - started_monotonic) * 1000)
                job.http_status_code = collected.http_status_code
                job.records_collected = len(seen)
                job.retries = collected.retries
                job.error_category = None
                job.error_message = None
                await db.commit()
            logger.info("Collection job completed", extra={"job_id": job_id, "source_id": source_id, "duration_ms": int((time.monotonic() - started_monotonic) * 1000), "status_code": collected.http_status_code})
            if notification_ids:
                await deliver_telegram_notifications(notification_ids)
        except CollectionError as exc:
            logger.warning("Collection job failed", extra={"job_id": job_id, "source_id": source_id, "error_category": exc.category})
            await _fail_job(job_id, exc.category, str(exc), exc.status_code, exc.retries, started_monotonic)
        except Exception as exc:
            logger.exception("Unexpected collection error", extra={"job_id": job_id, "source_id": source_id})
            await _fail_job(job_id, type(exc).__name__, "Unexpected collection error; see server logs", started_monotonic=started_monotonic)

