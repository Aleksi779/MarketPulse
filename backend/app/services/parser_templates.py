from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.secrets import decrypt_source_config, encrypt_source_config
from app.db.models import MonitoringSource, ParserTemplate, User, utcnow


async def add_shared_parsers_for_user(db: AsyncSession, user: User) -> int:
    """Copy shared parser presets into an account without copying any products."""
    templates = list((await db.scalars(select(ParserTemplate).order_by(ParserTemplate.name.asc()))).all())
    if not templates:
        return 0

    existing_urls = set((await db.scalars(
        select(MonitoringSource.url).where(MonitoringSource.user_id == user.id)
    )).all())
    now = utcnow()
    added = 0
    for template in templates:
        if template.url in existing_urls:
            continue
        configuration = encrypt_source_config(decrypt_source_config(template.configuration or {}))
        db.add(MonitoringSource(
            user_id=user.id,
            name=template.name,
            url=template.url,
            source_type=template.source_type,
            description=template.description,
            configuration=configuration,
            monitoring_interval=template.monitoring_interval,
            is_active=True,
            last_execution_status="never",
            next_run_at=now,
        ))
        existing_urls.add(template.url)
        added += 1
    return added
