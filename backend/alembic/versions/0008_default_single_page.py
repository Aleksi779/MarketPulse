"""Use one page for the shared parser presets and their unchanged copies.

Revision ID: 0008_default_single_page
Revises: 0007_rename_shared_parsers
"""
from __future__ import annotations

from copy import deepcopy

from alembic import op
import sqlalchemy as sa

revision = "0008_default_single_page"
down_revision = "0007_rename_shared_parsers"
branch_labels = None
depends_on = None

LEGACY_ALL_PAGES = {"dressup_bags": False, "leptopebi_pcshop": True}


def single_page_config(config: dict | None, legacy_all_pages: bool) -> dict | None:
    result = deepcopy(config or {})
    pagination = result.get("pagination")
    if not isinstance(pagination, dict):
        return None
    # Keep settings that an account has changed from the old preset.
    if (pagination.get("enabled") is not True
            or pagination.get("max_pages") != 5
            or pagination.get("all_pages", False) is not legacy_all_pages):
        return None
    pagination["max_pages"] = 1
    pagination["all_pages"] = False
    return result


def upgrade() -> None:
    connection = op.get_bind()
    templates = sa.table(
        "parser_templates", sa.column("id", sa.String()),
        sa.column("template_key", sa.String()), sa.column("url", sa.Text()),
        sa.column("configuration", sa.JSON()),
    )
    sources = sa.table(
        "monitoring_sources", sa.column("id", sa.String()),
        sa.column("url", sa.Text()), sa.column("configuration", sa.JSON()),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    rows = connection.execute(sa.select(templates).where(
        templates.c.template_key.in_(LEGACY_ALL_PAGES)
    )).mappings().all()
    for template in rows:
        old_all_pages = LEGACY_ALL_PAGES[template["template_key"]]
        config = single_page_config(template["configuration"], old_all_pages)
        if config is not None:
            connection.execute(templates.update().where(
                templates.c.id == template["id"]
            ).values(configuration=config))
        copies = connection.execute(sa.select(
            sources.c.id, sources.c.configuration
        ).where(sources.c.url == template["url"])).mappings().all()
        for source in copies:
            config = single_page_config(source["configuration"], old_all_pages)
            if config is not None:
                connection.execute(sources.update().where(
                    sources.c.id == source["id"]
                ).values(configuration=config, updated_at=sa.func.now()))


def downgrade() -> None:
    # Existing one-page settings cannot be distinguished from user edits.
    pass
