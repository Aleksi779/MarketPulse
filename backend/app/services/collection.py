from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import urlsplit

from sqlalchemy import func, select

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


def _url_origin(raw_url: str) -> tuple[str, str, int] | None:
    try:
        parsed = urlsplit(raw_url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
            return None
        return parsed.scheme.casefold(), parsed.hostname.rstrip(".").casefold(), parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError:
        return None


async def _preload_existing_products(db, source_id: str, records: list[NormalizedRecord]):
    urls = {str(record.url) for record in records}
    if not urls:
        return {}, {}, {}

    products = list((await db.scalars(
        select(Product)
        .where(Product.source_id == source_id, Product.product_url.in_(urls))
        .with_for_update()
    )).all())
    products_by_url = {product.product_url: product for product in products}
    product_ids = [product.id for product in products]
    if not product_ids:
        return products_by_url, {}, {}

    latest_snapshot_rank = select(
        ProductSnapshot.id.label("snapshot_id"),
        ProductSnapshot.product_id.label("product_id"),
        func.row_number().over(
            partition_by=ProductSnapshot.product_id,
            order_by=(ProductSnapshot.collected_at.desc(), ProductSnapshot.id.desc()),
        ).label("rank"),
    ).where(ProductSnapshot.product_id.in_(product_ids)).subquery()
    latest_snapshots = list((await db.scalars(
        select(ProductSnapshot)
        .join(latest_snapshot_rank, ProductSnapshot.id == latest_snapshot_rank.c.snapshot_id)
        .where(latest_snapshot_rank.c.rank == 1)
    )).all())
    snapshots_by_product_id = {snapshot.product_id: snapshot for snapshot in latest_snapshots}

    latest_price_rank = select(
        ProductSnapshot.id.label("snapshot_id"),
        ProductSnapshot.product_id.label("product_id"),
        func.row_number().over(
            partition_by=ProductSnapshot.product_id,
            order_by=(ProductSnapshot.collected_at.desc(), ProductSnapshot.id.desc()),
        ).label("rank"),
    ).where(ProductSnapshot.product_id.in_(product_ids), ProductSnapshot.price.is_not(None)).subquery()
    latest_price_snapshots = list((await db.scalars(
        select(ProductSnapshot)
        .join(latest_price_rank, ProductSnapshot.id == latest_price_rank.c.snapshot_id)
        .where(latest_price_rank.c.rank == 1)
    )).all())
    price_snapshots_by_product_id = {snapshot.product_id: snapshot for snapshot in latest_price_snapshots}
    return products_by_url, snapshots_by_product_id, price_snapshots_by_product_id


async def _capture_record(
    db,
    source: MonitoringSource,
    job: CollectionJob,
    record: NormalizedRecord,
    collected_at: datetime,
    *,
    products_by_url: dict[str, Product] | None = None,
    snapshots_by_product_id: dict[str, ProductSnapshot] | None = None,
    price_snapshots_by_product_id: dict[str, ProductSnapshot] | None = None,
    validated_origins: set[tuple[str, str, int]] | None = None,
) -> tuple[list[str], int]:
    url = str(record.url)
    if source.source_type != "demo":
        try:
            validated_origins = validated_origins if validated_origins is not None else set()
            for candidate in (url, record.image_url):
                if not candidate:
                    continue
                origin = _url_origin(candidate)
                if origin and origin in validated_origins:
                    continue
                await validate_public_url(candidate)
                if origin:
                    validated_origins.add(origin)
        except UnsafeTarget as exc:
            raise CollectionError(f"Collected product URL was rejected: {exc}", "unsafe_product_url") from exc
    product = products_by_url.get(url) if products_by_url is not None else None
    if products_by_url is None:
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
        if products_by_url is not None:
            products_by_url[url] = product

    if snapshots_by_product_id is not None:
        previous_snapshot = snapshots_by_product_id.get(product.id)
    elif created:
        previous_snapshot = None
    else:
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
            if price_snapshots_by_product_id is not None:
                price_snapshot = price_snapshots_by_product_id.get(product.id)
            else:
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
    if snapshots_by_product_id is not None:
        snapshots_by_product_id[product.id] = snapshot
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
            unique_records = list({str(record.url): record for record in collected.records}.values())
            async with AsyncSessionLocal() as db:
                job = await db.get(CollectionJob, job_id)
                source = await db.get(MonitoringSource, source_id)
                if not job or not source:
                    return
                if collected.configuration_update:
                    saved_configuration = decrypt_source_config(source.configuration)
                    saved_configuration.update(collected.configuration_update)
                    source.configuration = encrypt_source_config(saved_configuration)
                products_by_url, snapshots_by_product_id, price_snapshots_by_product_id = await _preload_existing_products(
                    db, source.id, unique_records
                )
                validated_origins: set[tuple[str, str, int]] = set()
                source_origin = _url_origin(source_url)
                if source_origin:
                    validated_origins.add(source_origin)
                for record in collected.records:
                    url = str(record.url)
                    if url in seen:
                        continue
                    seen.add(url)
                    ids, _ = await _capture_record(
                        db,
                        source,
                        job,
                        record,
                        now,
                        products_by_url=products_by_url,
                        snapshots_by_product_id=snapshots_by_product_id,
                        price_snapshots_by_product_id=price_snapshots_by_product_id,
                        validated_origins=validated_origins,
                    )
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

