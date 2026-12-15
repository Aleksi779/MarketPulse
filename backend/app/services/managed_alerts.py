from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import NotificationRule, User

PRICE_ALERT_KEY = "all_price_changes"


def add_managed_price_alert(db: AsyncSession, user: User) -> None:
    """Create the account's automatic rule. Empty filters include future products."""
    db.add(NotificationRule(
        user_id=user.id,
        managed_key=PRICE_ALERT_KEY,
        event_type="price_changed",
        threshold=0,
        threshold_unit="amount",
        direction="either",
        source_ids=[],
        product_ids=[],
        fields=["current_price"],
        check_interval_minutes=60,
        min_severity="low",
        channel="both",
        is_enabled=True,
    ))
