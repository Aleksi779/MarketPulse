"""Add product change fields to alert rules and collection snapshots.

Revision ID: 0005_alert_rule_fields
Revises: 0004_configurable_price_rules
"""
from alembic import op
import sqlalchemy as sa


revision = "0005_alert_rule_fields"
down_revision = "0004_configurable_price_rules"
branch_labels = None
depends_on = None


def _columns(table: str) -> set[str]:
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns(table, schema="public")}


def upgrade() -> None:
    if "fields" not in _columns("notification_rules"):
        op.add_column("notification_rules", sa.Column("fields", sa.JSON(), nullable=False, server_default=sa.text("'[]'")))
    snapshot_columns = _columns("product_snapshots")
    additions = (
        ("category", sa.String(length=120), sa.text("''"), False),
        ("source_published_at", sa.DateTime(timezone=True), None, True),
        ("source_position", sa.Integer(), None, True),
    )
    for name, column_type, default, nullable in additions:
        if name not in snapshot_columns:
            op.add_column("product_snapshots", sa.Column(name, column_type, nullable=nullable, server_default=default))
    op.execute(sa.text("""
        UPDATE product_snapshots AS snapshot
        SET category = product.category,
            source_published_at = product.source_published_at,
            source_position = product.source_position
        FROM products AS product
        WHERE snapshot.product_id = product.id
          AND snapshot.id = (
              SELECT latest.id
              FROM product_snapshots AS latest
              WHERE latest.product_id = snapshot.product_id
              ORDER BY latest.collected_at DESC
              LIMIT 1
          )
    """))


def downgrade() -> None:
    for name in ("source_position", "source_published_at", "category"):
        if name in _columns("product_snapshots"):
            op.drop_column("product_snapshots", name)
    if "fields" in _columns("notification_rules"):
        op.drop_column("notification_rules", "fields")
