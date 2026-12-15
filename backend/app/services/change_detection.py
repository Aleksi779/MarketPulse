from __future__ import annotations

import hashlib
import json
from decimal import Decimal, InvalidOperation


def percentage_change(previous: Decimal | None, current: Decimal | None) -> Decimal | None:
    if previous is None or current is None or previous == 0:
        return None
    try:
        return (((current - previous) / previous) * Decimal("100")).quantize(Decimal("0.0001"))
    except (InvalidOperation, ZeroDivisionError):
        return None


def price_severity(percentage: Decimal | None) -> str:
    if percentage is None:
        return "low"
    movement = abs(percentage)
    if movement >= Decimal("30"):
        return "critical"
    if movement >= Decimal("15"):
        return "high"
    if movement >= Decimal("5"):
        return "medium"
    return "low"


def event_fingerprint(product_id: str | None, source_id: str | None, event_type: str, previous, current, *, occurrence: str | None = None) -> str:
    values = {"product": product_id, "source": source_id, "type": event_type, "previous": previous, "current": current}
    if occurrence is not None:
        values["occurrence"] = occurrence
    body = json.dumps(
        values,
        sort_keys=True,
        ensure_ascii=False,
        default=str,
        separators=(",", ":"),
    )
    return hashlib.sha256(body.encode("utf-8")).hexdigest()

