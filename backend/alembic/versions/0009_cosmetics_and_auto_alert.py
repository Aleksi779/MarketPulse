"""Share the cosmetics parser and create one automatic price alert per account.

Revision ID: 0009_cosmetics_auto_alert
Revises: 0008_default_single_page
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

from alembic import op
import sqlalchemy as sa

revision = "0009_cosmetics_auto_alert"
down_revision = "0008_default_single_page"
branch_labels = None
depends_on = None

COSMETICS_URL = "https://velvet.ge/product-category/koreuli-kosmetika/%e1%83%90%e1%83%9c%e1%83%a2%e1%83%98%e1%83%90%e1%83%a1%e1%83%90%e1%83%99%e1%83%9d%e1%83%91%e1%83%a0%e1%83%98%e1%83%95%e1%83%98/"
FALLBACK_CONFIG = {
    "selectors": {
        "item": "main.site-main div.ast-woocommerce-container ul.products > li.product",
        "name": "h2.woocommerce-loop-product__title",
        "url": "a.ast-loop-product__link::attr(href)",
        "price": "span.woocommerce-Price-amount.amount",
    },
    "render_js": False,
    "timeout": 20,
    "pagination": {"enabled": False, "start": 1, "max_pages": 1, "all_pages": False},
}


def upgrade() -> None:
    connection = op.get_bind()
    op.add_column("notification_rules", sa.Column("managed_key", sa.String(40), nullable=True))
    op.create_index("uq_notification_rules_user_managed", "notification_rules", ["user_id", "managed_key"], unique=True)

    templates = sa.table(
        "parser_templates", sa.column("id", sa.String()), sa.column("template_key", sa.String()),
        sa.column("name", sa.String()), sa.column("url", sa.Text()), sa.column("source_type", sa.String()),
        sa.column("description", sa.Text()), sa.column("configuration", sa.JSON()),
        sa.column("monitoring_interval", sa.Integer()), sa.column("created_at", sa.DateTime(timezone=True)),
    )
    sources = sa.table(
        "monitoring_sources", sa.column("id", sa.String()), sa.column("user_id", sa.String()),
        sa.column("name", sa.String()), sa.column("url", sa.Text()), sa.column("source_type", sa.String()),
        sa.column("description", sa.Text()), sa.column("configuration", sa.JSON()),
        sa.column("monitoring_interval", sa.Integer()), sa.column("is_active", sa.Boolean()),
        sa.column("last_checked_at", sa.DateTime(timezone=True)), sa.column("last_success_at", sa.DateTime(timezone=True)),
        sa.column("last_execution_status", sa.String()), sa.column("next_run_at", sa.DateTime(timezone=True)),
        sa.column("created_at", sa.DateTime(timezone=True)), sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    rules = sa.table(
        "notification_rules", sa.column("id", sa.String()), sa.column("user_id", sa.String()),
        sa.column("managed_key", sa.String()), sa.column("event_type", sa.String()),
        sa.column("threshold", sa.Numeric(10, 4)), sa.column("threshold_unit", sa.String()),
        sa.column("direction", sa.String()), sa.column("source_ids", sa.JSON()), sa.column("product_ids", sa.JSON()),
        sa.column("fields", sa.JSON()), sa.column("check_interval_minutes", sa.Integer()),
        sa.column("min_severity", sa.String()), sa.column("channel", sa.String()),
        sa.column("is_enabled", sa.Boolean()), sa.column("created_at", sa.DateTime(timezone=True)),
    )
    now = datetime.now(timezone.utc)
    template = connection.execute(sa.select(templates).where(
        templates.c.template_key == "velvet_cosmetics"
    )).mappings().first()
    if template is None:
        candidates = connection.execute(sa.select(sources).where(
            sources.c.name == "კოსმეტიკა", sources.c.source_type == "html"
        ).order_by(sources.c.created_at)).mappings().all()
        original = next((row for row in candidates if urlsplit(row["url"]).hostname in {"velvet.ge", "www.velvet.ge"}), None)
        url, config, interval = COSMETICS_URL, FALLBACK_CONFIG, 60
        if original:
            parsed = urlsplit(original["url"])
            url = urlunsplit((parsed.scheme, parsed.hostname or "velvet.ge", parsed.path, "", ""))
            saved = original["configuration"] or {}
            if isinstance(saved, str):
                saved = json.loads(saved)
            # Only public parsing settings may be shared with other accounts.
            config = {key: saved[key] for key in ("selectors", "render_js", "timeout", "pagination") if key in saved}
            interval = max(5, int(original["monitoring_interval"] or 60))
        template = {
            "id": str(uuid4()), "template_key": "velvet_cosmetics", "name": "კოსმეტიკა",
            "url": url, "source_type": "html", "description": "", "configuration": config,
            "monitoring_interval": interval, "created_at": now,
        }
        connection.execute(templates.insert().values(**template))

    users = connection.execute(sa.text("SELECT id FROM users")).scalars().all()
    # Preserve previous rules for history, while stopping their notifications.
    connection.execute(rules.update().where(rules.c.managed_key.is_(None)).values(is_enabled=False))
    for user_id in users:
        existing_source = connection.execute(sa.select(sources.c.id).where(
            sources.c.user_id == user_id, sources.c.url == template["url"]
        ).limit(1)).first()
        if not existing_source:
            connection.execute(sources.insert().values(
                id=str(uuid4()), user_id=user_id, name=template["name"], url=template["url"],
                source_type=template["source_type"], description=template["description"],
                configuration=template["configuration"], monitoring_interval=template["monitoring_interval"],
                is_active=True, last_checked_at=None, last_success_at=None, last_execution_status="never",
                next_run_at=now, created_at=now, updated_at=now,
            ))
        existing_rule = connection.execute(sa.select(rules.c.id).where(
            rules.c.user_id == user_id, rules.c.managed_key == "all_price_changes"
        ).limit(1)).first()
        if not existing_rule:
            connection.execute(rules.insert().values(
                id=str(uuid4()), user_id=user_id, managed_key="all_price_changes", event_type="price_changed",
                threshold=Decimal("0"), threshold_unit="amount", direction="either", source_ids=[], product_ids=[],
                fields=["current_price"], check_interval_minutes=60, min_severity="low", channel="both",
                is_enabled=True, created_at=now,
            ))


def downgrade() -> None:
    # Keep parser copies and any products collected from them.
    op.execute("DELETE FROM notification_rules WHERE managed_key = 'all_price_changes'")
    op.drop_index("uq_notification_rules_user_managed", table_name="notification_rules")
    op.drop_column("notification_rules", "managed_key")
