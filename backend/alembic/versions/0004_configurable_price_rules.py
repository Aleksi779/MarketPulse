"""Add parser-scoped scheduled price rules and per-user Telegram bot credentials.

Revision ID: 0004_configurable_price_rules
Revises: 0003_product_source_position
"""
from alembic import op
import sqlalchemy as sa


revision = "0004_configurable_price_rules"
down_revision = "0003_product_source_position"
branch_labels = None
depends_on = None


def _columns(table: str) -> set[str]:
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns(table, schema="public")}


def _indexes(table: str) -> set[str]:
    return {index["name"] for index in sa.inspect(op.get_bind()).get_indexes(table, schema="public")}


def upgrade() -> None:
    if "telegram_bot_token_encrypted" not in _columns("users"):
        op.add_column("users", sa.Column("telegram_bot_token_encrypted", sa.Text(), nullable=True))

    job_columns = _columns("collection_jobs")
    if "notification_rule_ids" not in job_columns:
        op.add_column("collection_jobs", sa.Column("notification_rule_ids", sa.JSON(), nullable=True))

    rule_columns = _columns("notification_rules")
    additions = [
        ("threshold_unit", sa.String(length=16), sa.text("'percent'"), False),
        ("direction", sa.String(length=16), sa.text("'either'"), False),
        ("source_ids", sa.JSON(), sa.text("'[]'"), False),
        ("product_ids", sa.JSON(), sa.text("'[]'"), False),
        ("min_price", sa.Numeric(14, 2), None, True),
        ("max_price", sa.Numeric(14, 2), None, True),
        ("currency", sa.String(length=8), None, True),
        ("check_interval_minutes", sa.Integer(), sa.text("60"), False),
        ("next_run_at", sa.DateTime(timezone=True), None, True),
        ("last_checked_at", sa.DateTime(timezone=True), None, True),
    ]
    for name, column_type, default, nullable in additions:
        if name not in rule_columns:
            op.add_column("notification_rules", sa.Column(name, column_type, nullable=nullable, server_default=default))
    indexes = _indexes("notification_rules")
    if "ix_notification_rules_next_run_at" not in indexes:
        op.create_index("ix_notification_rules_next_run_at", "notification_rules", ["next_run_at"])


def downgrade() -> None:
    indexes = _indexes("notification_rules")
    if "ix_notification_rules_next_run_at" in indexes:
        op.drop_index("ix_notification_rules_next_run_at", table_name="notification_rules")
    for name in (
        "last_checked_at", "next_run_at", "check_interval_minutes", "currency", "max_price", "min_price",
        "product_ids", "source_ids", "direction", "threshold_unit",
    ):
        if name in _columns("notification_rules"):
            op.drop_column("notification_rules", name)
    if "notification_rule_ids" in _columns("collection_jobs"):
        op.drop_column("collection_jobs", "notification_rule_ids")
    if "telegram_bot_token_encrypted" in _columns("users"):
        op.drop_column("users", "telegram_bot_token_encrypted")
