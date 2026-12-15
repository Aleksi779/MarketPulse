from __future__ import annotations

import re
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime


def normalize_text(value: object, max_length: int = 5000) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        value = " ".join(str(item) for item in value) if isinstance(value, list) else str(value)
    return re.sub(r"\s+", " ", str(value)).strip()[:max_length]


def normalize_source_date(value: object) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime(value.year, value.month, value.day)
    elif isinstance(value, (int, float)) and value > 0:
        timestamp = float(value) / 1000 if value > 10_000_000_000 else float(value)
        try:
            parsed = datetime.fromtimestamp(timestamp, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    else:
        raw = normalize_text(value, 180)
        if not raw:
            return None
        month_names = {
            "იანვარი": "Jan", "იანვარს": "Jan", "თებერვალი": "Feb", "თებერვალს": "Feb",
            "მარტი": "Mar", "მარტს": "Mar", "აპრილი": "Apr", "აპრილს": "Apr",
            "მაისი": "May", "მაისს": "May", "ივნისი": "Jun", "ივნისს": "Jun",
            "ივლისი": "Jul", "ივლისს": "Jul", "აგვისტო": "Aug", "აგვისტოს": "Aug",
            "სექტემბერი": "Sep", "სექტემბერს": "Sep", "ოქტომბერი": "Oct", "ოქტომბერს": "Oct",
            "ნოემბერი": "Nov", "ნოემბერს": "Nov", "დეკემბერი": "Dec", "დეკემბერს": "Dec",
        }
        normalized = raw
        for local_name, english_name in month_names.items():
            normalized = re.sub(local_name, english_name, normalized, flags=re.IGNORECASE)
        normalized = re.sub(r"\b(?:published|posted|updated|created|date)\s*(?:on|at|:)?\s*", "", normalized, flags=re.IGNORECASE)
        candidates = [normalized, raw]
        iso_match = re.search(r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?", normalized)
        if iso_match:
            candidates.insert(0, iso_match.group(0))
        formats = (
            "%Y-%m-%d", "%Y-%m", "%d.%m.%Y", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y",
            "%d %b %Y", "%d %B %Y", "%b %d %Y", "%B %d %Y", "%b %d, %Y", "%B %d, %Y",
            "%d %b, %Y", "%d %B, %Y", "%Y%m%d",
        )
        parsed = None
        for candidate in candidates:
            iso_value = candidate.replace("Z", "+00:00")
            try:
                parsed = datetime.fromisoformat(iso_value)
                break
            except ValueError:
                pass
            try:
                parsed = parsedate_to_datetime(candidate)
                break
            except (TypeError, ValueError, OverflowError):
                pass
            for fmt in formats:
                try:
                    parsed = datetime.strptime(candidate, fmt)
                    break
                except ValueError:
                    continue
            if parsed is not None:
                break
        if parsed is None:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def sort_by_source_date(records: list) -> list:
    """Sort dated records newest first; keep undated records in their original order at the end."""
    dated = [record for record in records if getattr(record, "source_date", None) is not None]
    undated = [record for record in records if getattr(record, "source_date", None) is None]
    dated.sort(key=lambda record: record.source_date, reverse=True)
    ordered = dated + undated
    for position, record in enumerate(ordered):
        record.source_position = position
    return ordered


def normalize_price(value: object) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value.quantize(Decimal("0.01")) if value >= 0 else None
    if isinstance(value, (int, float)):
        try:
            number = Decimal(str(value))
            return number.quantize(Decimal("0.01")) if number >= 0 else None
        except InvalidOperation:
            return None
    raw = normalize_text(value, 120)
    raw = re.sub(r"[^0-9,.-]", "", raw)
    if not raw:
        return None
    if "," in raw and "." in raw:
        decimal_separator = "," if raw.rfind(",") > raw.rfind(".") else "."
        thousands_separator = "." if decimal_separator == "," else ","
        raw = raw.replace(thousands_separator, "").replace(decimal_separator, ".")
    elif "," in raw:
        tail = raw.rsplit(",", 1)[1]
        raw = raw.replace(",", "." if len(tail) in {1, 2} else "")
    try:
        number = Decimal(raw)
    except InvalidOperation:
        return None
    return number.quantize(Decimal("0.01")) if number >= 0 else None


def normalize_currency(value: object, raw_price: object = None) -> str:
    candidate = normalize_text(value, 8).upper()
    if re.fullmatch(r"[A-Z]{3,8}", candidate):
        return candidate
    raw = normalize_text(raw_price, 80).upper()
    for marker, currency in (("₾", "GEL"), ("GEL", "GEL"), ("₺", "TRY"), ("TRY", "TRY"), ("€", "EUR"), ("EUR", "EUR"), ("£", "GBP"), ("GBP", "GBP"), ("$", "USD"), ("USD", "USD")):
        if marker in raw:
            return currency
    return "USD"


def normalize_availability(value: object) -> str:
    text = normalize_text(value, 120).lower()
    if not text:
        return "unknown"
    if any(term in text for term in ("out of stock", "outofstock", "sold out", "unavailable", "არ არის", "ამოწურული", "მარაგში არ")):
        return "out_of_stock"
    if any(term in text for term in ("preorder", "pre-order", "წინასწარი შეკვეთა")):
        return "preorder"
    if any(term in text for term in ("in stock", "instock", "available", "available now", "მარაგშია", "ხელმისაწვდომია", "in-stock")):
        return "in_stock"
    return "unknown"

