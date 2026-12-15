from __future__ import annotations

import hashlib
import math
from datetime import datetime, timezone
from decimal import Decimal

from app.collectors.base import BaseCollector, CollectorResult, NormalizedRecord
from app.db.models import MonitoringSource


DEMO_PRODUCTS = [
    ("DEMO · Atlas 14 Laptop", "Northstar", "Electronics", Decimal("1199.00"), "in_stock"),
    ("DEMO · OrbitBook Air", "Orbit", "Electronics", Decimal("1049.00"), "in_stock"),
    ("DEMO · Meridian Pro 16", "Meridian", "Electronics", Decimal("1599.00"), "in_stock"),
    ("DEMO · Pulse Wireless Headphones", "Pulse", "Audio", Decimal("229.00"), "out_of_stock"),
]


class DemoCollector(BaseCollector):
    async def collect(self, source: MonitoringSource) -> CollectorResult:
        seed = int(hashlib.sha256(source.id.encode()).hexdigest()[:8], 16)
        phase = datetime.now(timezone.utc).hour / 24 * math.tau
        rows = []
        configured = (source.configuration or {}).get("demo_items")
        if isinstance(configured, list) and configured:
            definitions = [
                (str(item.get("name", "DEMO · Market item")), str(item.get("brand", "Demo")), str(item.get("category", "General")), Decimal(str(item.get("base_price", 100))), str(item.get("availability", "in_stock")), str(item.get("url", "")))
                for item in configured[:50]
                if isinstance(item, dict)
            ]
        else:
            definitions = [(*item, "") for item in DEMO_PRODUCTS]
        for index, (name, brand, category, base, availability, configured_url) in enumerate(definitions):
            wave = math.sin(phase + (seed % 100) / 25 + index) * (0.04 + index * 0.012)
            price = (base * Decimal(str(1 + wave))).quantize(Decimal("0.01"))
            rows.append(NormalizedRecord(
                product_name=name,
                price=price,
                currency="USD",
                availability=("in_stock" if datetime.now(timezone.utc).hour % 13 == index else availability),
                url=configured_url or f"https://demo.marketpulse.invalid/{source.id}/{index + 1}",
                description="Simulated market data for demonstration. This is not a real product or observation.",
                brand=brand,
                category=category,
            ))
        return CollectorResult(records=rows, source_label="SIMULATED DEMO DATA")

