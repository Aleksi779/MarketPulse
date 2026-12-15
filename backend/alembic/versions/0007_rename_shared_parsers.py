"""Rename the shared store parsers.

Revision ID: 0007_rename_shared_parsers
Revises: 0006_shared_parser_templates
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0007_rename_shared_parsers"
down_revision = "0006_shared_parser_templates"
branch_labels = None
depends_on = None


RENAMES = (
    ("dressup_bags", "dressup bags", "dressup ჩანთები"),
    ("leptopebi_pcshop", "leptopebi pcshop", "pcshop.ge ლეპტოპები"),
)


def upgrade() -> None:
    bind = op.get_bind()
    for template_key, old_name, new_name in RENAMES:
        bind.execute(
            sa.text("""
                UPDATE monitoring_sources
                SET name = :new_name
                WHERE lower(trim(name)) = :old_name
                  AND url IN (
                      SELECT url FROM parser_templates
                      WHERE template_key = :template_key
                  )
            """),
            {"template_key": template_key, "old_name": old_name, "new_name": new_name},
        )
        bind.execute(
            sa.text("""
                UPDATE parser_templates
                SET name = :new_name
                WHERE template_key = :template_key
            """),
            {"template_key": template_key, "new_name": new_name},
        )


def downgrade() -> None:
    bind = op.get_bind()
    for template_key, old_name, new_name in RENAMES:
        bind.execute(
            sa.text("""
                UPDATE monitoring_sources
                SET name = :old_name
                WHERE name = :new_name
                  AND url IN (
                      SELECT url FROM parser_templates
                      WHERE template_key = :template_key
                  )
            """),
            {"template_key": template_key, "old_name": old_name, "new_name": new_name},
        )
        bind.execute(
            sa.text("""
                UPDATE parser_templates
                SET name = :old_name
                WHERE template_key = :template_key
            """),
            {"template_key": template_key, "old_name": old_name},
        )
