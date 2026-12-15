from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import or_, select

from app.core.config import settings
from app.db.models import CollectionJob, MonitoringSource, NotificationRule, Product, utcnow
from app.db.session import AsyncSessionLocal
from app.services.collection import run_collection_job

logger = logging.getLogger(__name__)
scheduler = AsyncIOScheduler(timezone="UTC")
_tasks: set[asyncio.Task] = set()


async def resume_pending_collection_jobs() -> None:
    """Resume jobs persisted as queued/running when the previous process stopped."""
    async with AsyncSessionLocal() as db:
        job_ids = list((await db.scalars(
            select(CollectionJob.id)
            .where(CollectionJob.status.in_(["queued", "running"]))
            .order_by(CollectionJob.started_at.asc())
            .limit(200)
        )).all())
    for job_id in job_ids:
        task = asyncio.create_task(run_collection_job(job_id), name=f"marketpulse-recovered-{job_id}")
        _tasks.add(task)
        task.add_done_callback(_tasks.discard)
    if job_ids:
        logger.info("Resuming interrupted collection jobs", extra={"job_count": len(job_ids)})


async def dispatch_due_sources() -> None:
    now = utcnow()
    new_job_ids: list[str] = []
    async with AsyncSessionLocal() as db:
        scheduled_sources = list((await db.scalars(
            select(MonitoringSource)
            .where(
                MonitoringSource.is_active.is_(True),
                MonitoringSource.source_type != "demo",
                or_(MonitoringSource.next_run_at.is_(None), MonitoringSource.next_run_at <= now),
            )
            .order_by(MonitoringSource.next_run_at.asc().nullsfirst())
            .limit(100)
        )).all())
        due_rule_rows = list((await db.scalars(select(NotificationRule).where(
            NotificationRule.is_enabled.is_(True),
            NotificationRule.managed_key.is_(None),
            or_(NotificationRule.next_run_at.is_(None), NotificationRule.next_run_at <= now),
        ).order_by(NotificationRule.next_run_at.asc().nullsfirst()).limit(500))).all())
        rule_ids_by_source: dict[str, list[str]] = {}
        due_rules_by_id = {rule.id: rule for rule in due_rule_rows}
        for rule in due_rule_rows:
            selected_source_ids = list(rule.source_ids or [])
            if rule.product_ids:
                product_sources = set((await db.scalars(select(Product.source_id).where(
                    Product.user_id == rule.user_id,
                    Product.id.in_(rule.product_ids),
                    Product.is_active.is_(True),
                    Product.is_demo.is_(False),
                ))).all())
                selected_source_ids = [source_id for source_id in selected_source_ids if source_id in product_sources] if selected_source_ids else list(product_sources)
            if not selected_source_ids:
                selected_source_ids = list((await db.scalars(select(MonitoringSource.id).where(
                    MonitoringSource.user_id == rule.user_id,
                    MonitoringSource.is_active.is_(True),
                    MonitoringSource.source_type != "demo",
                ))).all())
            for source_id in dict.fromkeys(selected_source_ids):
                rule_ids_by_source.setdefault(source_id, []).append(rule.id)

        scheduled_ids = {source.id for source in scheduled_sources}
        candidate_ids = scheduled_ids | set(rule_ids_by_source)
        if not candidate_ids:
            return
        sources = list((await db.scalars(select(MonitoringSource).where(
            MonitoringSource.id.in_(candidate_ids),
            MonitoringSource.is_active.is_(True),
            MonitoringSource.source_type != "demo",
        ))).all())
        for source in sources:
            rule_ids = list(dict.fromkeys(rule_ids_by_source.get(source.id, [])))
            existing = await db.scalar(select(CollectionJob).where(
                CollectionJob.source_id == source.id,
                CollectionJob.status.in_(["queued", "running"]),
            ).order_by(CollectionJob.started_at.desc()).limit(1))
            if existing:
                if rule_ids and existing.status == "queued":
                    attached = list(existing.notification_rule_ids or [])
                    existing.notification_rule_ids = list(dict.fromkeys([*attached, *rule_ids]))
                    for rule_id in rule_ids:
                        rule = due_rules_by_id.get(rule_id)
                        if rule:
                            rule.last_checked_at = now
                            rule.next_run_at = now + timedelta(minutes=rule.check_interval_minutes)
                continue
            if source.id in scheduled_ids:
                source.next_run_at = now + timedelta(minutes=source.monitoring_interval)
            job = CollectionJob(
                user_id=source.user_id,
                source_id=source.id,
                status="queued",
                started_at=now,
                notification_rule_ids=rule_ids,
            )
            db.add(job)
            await db.flush()
            new_job_ids.append(job.id)
            for rule_id in rule_ids:
                rule = due_rules_by_id.get(rule_id)
                if rule:
                    rule.last_checked_at = now
                    rule.next_run_at = now + timedelta(minutes=rule.check_interval_minutes)
        await db.commit()
    for job_id in new_job_ids:
        task = asyncio.create_task(run_collection_job(job_id), name=f"marketpulse-collection-{job_id}")
        _tasks.add(task)
        task.add_done_callback(_tasks.discard)


def start_scheduler() -> None:
    if not settings.scheduler_enabled or scheduler.running:
        return
    scheduler.add_job(
        dispatch_due_sources,
        "interval",
        seconds=30,
        id="dispatch-due-sources",
        max_instances=1,
        coalesce=True,
        replace_existing=True,
        next_run_time=utcnow(),
    )
    scheduler.start()
    logger.info("Monitoring scheduler started")


async def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
    if _tasks:
        _, pending = await asyncio.wait(_tasks, timeout=10)
        for task in pending:
            task.cancel()
    logger.info("Monitoring scheduler stopped")


def scheduler_status() -> str:
    if not settings.scheduler_enabled:
        return "disabled"
    return "running" if scheduler.running else "stopped"

