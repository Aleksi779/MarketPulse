"""Persist dates detected from product listing pages.

Revision ID: 0002_product_source_date
Revises: 0001_marketpulse
"""
from alembic import op
import sqlalchemy as sa


revision = "0002_product_source_date"
down_revision = "0001_marketpulse"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column["name"] for column in inspector.get_columns("products", schema="public")}
    indexes = {index["name"] for index in inspector.get_indexes("products", schema="public")}
    if "source_published_at" not in columns:
        op.add_column("products", sa.Column("source_published_at", sa.DateTime(timezone=True), nullable=True))
    if "ix_products_source_published_at" not in indexes and "ix_products_source_order" not in indexes:
        op.create_index("ix_products_source_published_at", "products", ["source_id", "source_published_at"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    indexes = {index["name"] for index in inspector.get_indexes("products", schema="public")}
    columns = {column["name"] for column in inspector.get_columns("products", schema="public")}
    if "ix_products_source_published_at" in indexes:
        op.drop_index("ix_products_source_published_at", table_name="products")
    if "source_published_at" in columns:
        op.drop_column("products", "source_published_at")
