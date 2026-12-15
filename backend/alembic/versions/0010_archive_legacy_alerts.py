"""Keep previously disabled rules separate from new user-created rules.

Revision ID: 0010_archive_legacy_alerts
Revises: 0009_cosmetics_auto_alert
"""
from alembic import op
import sqlalchemy as sa

revision = "0010_archive_legacy_alerts"
down_revision = "0009_cosmetics_auto_alert"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The previous interface created custom rules with event_type "all".
    # Keep those visible and paused so the owner can choose to resume them.
    # Mark the older automatic defaults as historical.
    op.execute(sa.text("""
        UPDATE notification_rules
        SET managed_key = 'legacy:' || replace(id, '-', '')
        WHERE managed_key IS NULL
          AND json_array_length(source_ids) = 0
          AND json_array_length(product_ids) = 0
          AND channel = 'in_app' AND threshold_unit = 'percent' AND direction = 'either'
          AND (
            (event_type = 'price_changed' AND threshold = 5 AND min_severity = 'medium')
            OR (event_type IN ('availability_changed', 'source_failure') AND threshold = 0 AND min_severity = 'low')
          )
    """))


def downgrade() -> None:
    op.execute(sa.text("""
        UPDATE notification_rules SET managed_key = NULL
        WHERE managed_key LIKE 'legacy:%'
    """))
