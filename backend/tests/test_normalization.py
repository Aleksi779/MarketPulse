from decimal import Decimal

from app.collectors.normalize import normalize_availability, normalize_currency, normalize_price, normalize_text


def test_price_normalization_handles_currency_and_locale_formats():
    assert normalize_price("$1,299.95") == Decimal("1299.95")
    assert normalize_price("1.299,95 €") == Decimal("1299.95")
    assert normalize_price("29,9") == Decimal("29.90")
    assert normalize_price("-10") is None
    assert normalize_price("not a price") is None


def test_currency_and_availability_normalization():
    assert normalize_currency(None, "150 ₾") == "GEL"
    assert normalize_availability("Only 2 in stock") == "in_stock"
    assert normalize_availability("OutOfStock") == "out_of_stock"
    assert normalize_availability("Pre-order now") == "preorder"
    assert normalize_text("  Market\nPulse ") == "Market Pulse"
