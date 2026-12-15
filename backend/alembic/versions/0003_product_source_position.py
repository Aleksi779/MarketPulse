"""Preserve the position of items on a source page.

Revision ID: 0003_product_source_position
Revises: 0002_product_source_date
"""
from alembic import op
import sqlalchemy as sa


revision = "0003_product_source_position"
down_revision = "0002_product_source_date"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column["name"] for column in inspector.get_columns("products", schema="public")}
    indexes = {index["name"] for index in inspector.get_indexes("products", schema="public")}
    if "source_position" not in columns:
        op.add_column("products", sa.Column("source_position", sa.Integer(), nullable=True))
    if "ix_products_source_published_at" in indexes:
        op.drop_index("ix_products_source_published_at", table_name="products")
    if "ix_products_source_order" not in indexes:
        op.create_index("ix_products_source_order", "products", ["source_id", "source_published_at", "source_position"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    indexes = {index["name"] for index in inspector.get_indexes("products", schema="public")}
    columns = {column["name"] for column in inspector.get_columns("products", schema="public")}
    if "ix_products_source_order" in indexes:
        op.drop_index("ix_products_source_order", table_name="products")
    if "source_position" in columns:
        op.drop_column("products", "source_position")
    if "ix_products_source_published_at" not in indexes:
        op.create_index("ix_products_source_published_at", "products", ["source_id", "source_published_at"])
