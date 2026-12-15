"""Share parser presets while keeping products account-specific.

Revision ID: 0006_shared_parser_templates
Revises: 0005_alert_rule_fields
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import uuid4

from alembic import op
import sqlalchemy as sa

from app.core.secrets import SECRET_TERMS, decrypt_source_config, encrypt_source_config


revision = "0006_shared_parser_templates"
down_revision = "0005_alert_rule_fields"
branch_labels = None
depends_on = None

PARSER_KEYS = {
    "dressup bags": "dressup_bags",
    "leptopebi pcshop": "leptopebi_pcshop",
}


def _safe_url(value: str) -> str:
    parsed = urlsplit(value)
    query = [
        (key, item)
        for key, item in parse_qsl(parsed.query, keep_blank_values=True)
        if not any(term in key.casefold() for term in SECRET_TERMS)
    ]
    host = parsed.hostname or ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    if parsed.port:
        host = f"{host}:{parsed.port}"
    return urlunsplit((parsed.scheme, host, parsed.path, urlencode(query), ""))


def _safe_configuration(value) -> dict:
    if isinstance(value, str):
        value = json.loads(value or "{}")
    configuration = decrypt_source_config(value if isinstance(value, dict) else {})
    # The presets are public catalog pages. Never copy one account's custom
    # authentication headers or secret query parameters to another account.
    configuration.pop("headers", None)
    query_params = configuration.get("query_params")
    if isinstance(query_params, dict):
        configuration["query_params"] = {
            key: item for key, item in query_params.items()
            if not any(term in str(key).casefold() for term in SECRET_TERMS)
        }
    return encrypt_source_config(configuration)


def upgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("parser_templates", schema="public" if bind.dialect.name == "postgresql" else None):
        op.create_table(
            "parser_templates",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("template_key", sa.String(length=80), nullable=False),
            sa.Column("name", sa.String(length=160), nullable=False),
            sa.Column("url", sa.Text(), nullable=False),
            sa.Column("source_type", sa.String(length=20), nullable=False),
            sa.Column("description", sa.Text(), nullable=False, server_default=""),
            sa.Column("configuration", sa.JSON(), nullable=False),
            sa.Column("monitoring_interval", sa.Integer(), nullable=False, server_default="60"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("template_key", name="uq_parser_templates_key"),
            schema="public" if bind.dialect.name == "postgresql" else None,
        )
        op.create_index(
            "ix_parser_templates_template_key",
            "parser_templates",
            ["template_key"],
            schema="public" if bind.dialect.name == "postgresql" else None,
        )

    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE public.parser_templates ENABLE ROW LEVEL SECURITY")
        op.execute("""
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            EXECUTE 'REVOKE ALL ON public.parser_templates FROM anon';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            EXECUTE 'REVOKE ALL ON public.parser_templates FROM authenticated';
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
            EXECUTE 'GRANT ALL ON public.parser_templates TO service_role';
          END IF;
        END $$;
        """)

    templates_table = sa.table(
        "parser_templates",
        sa.column("id", sa.String()), sa.column("template_key", sa.String()),
        sa.column("name", sa.String()), sa.column("url", sa.Text()),
        sa.column("source_type", sa.String()), sa.column("description", sa.Text()),
        sa.column("configuration", sa.JSON()), sa.column("monitoring_interval", sa.Integer()),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    source_rows = bind.execute(sa.text("""
        SELECT name, url, source_type, description, configuration, monitoring_interval
        FROM monitoring_sources
        WHERE lower(name) IN ('dressup bags', 'leptopebi pcshop')
          AND source_type <> 'demo'
        ORDER BY created_at ASC
    """)).mappings().all()

    canonical: dict[str, dict] = {}
    for row in source_rows:
        normalized_name = str(row["name"]).strip().casefold()
        template_key = PARSER_KEYS.get(normalized_name)
        if not template_key or template_key in canonical:
            continue
        canonical[template_key] = {
            "id": str(uuid4()),
            "template_key": template_key,
            "name": str(row["name"]).strip(),
            "url": _safe_url(str(row["url"])),
            "source_type": str(row["source_type"]),
            "description": "",
            "configuration": _safe_configuration(row["configuration"]),
            "monitoring_interval": int(row["monitoring_interval"] or 60),
            "created_at": datetime.now(timezone.utc),
        }
    for template in canonical.values():
        bind.execute(templates_table.insert().values(**template))

    if not canonical:
        return

    users = bind.execute(sa.text("SELECT id FROM users ORDER BY created_at ASC")).mappings().all()
    source_insert = sa.table(
        "monitoring_sources",
        sa.column("id", sa.String()), sa.column("user_id", sa.String()),
        sa.column("name", sa.String()), sa.column("url", sa.Text()),
        sa.column("source_type", sa.String()), sa.column("description", sa.Text()),
        sa.column("configuration", sa.JSON()), sa.column("monitoring_interval", sa.Integer()),
        sa.column("is_active", sa.Boolean()), sa.column("last_checked_at", sa.DateTime(timezone=True)),
        sa.column("last_success_at", sa.DateTime(timezone=True)), sa.column("last_execution_status", sa.String()),
        sa.column("next_run_at", sa.DateTime(timezone=True)), sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    now = datetime.now(timezone.utc)
    for user in users:
        for template in canonical.values():
            exists = bind.execute(sa.text("""
                SELECT id FROM monitoring_sources
                WHERE user_id = :user_id AND url = :url
                LIMIT 1
            """), {"user_id": user["id"], "url": template["url"]}).first()
            if exists:
                continue
            bind.execute(source_insert.insert().values(
                id=str(uuid4()),
                user_id=user["id"],
                name=template["name"],
                url=template["url"],
                source_type=template["source_type"],
                description=template["description"],
                configuration=template["configuration"],
                monitoring_interval=template["monitoring_interval"],
                is_active=True,
                last_checked_at=None,
                last_success_at=None,
                last_execution_status="never",
                next_run_at=now,
                created_at=now,
                updated_at=now,
            ))


def downgrade() -> None:
    bind = op.get_bind()
    if sa.inspect(bind).has_table("parser_templates", schema="public" if bind.dialect.name == "postgresql" else None):
        op.drop_table("parser_templates", schema="public" if bind.dialect.name == "postgresql" else None)
