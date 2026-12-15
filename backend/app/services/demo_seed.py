from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    AIReport,
    ChangeEvent,
    CollectionJob,
    MonitoringSource,
    Product,
    ProductSnapshot,
    User,
    utcnow,
)
from app.services.change_detection import event_fingerprint, percentage_change, price_severity

SOURCES = [
    "DEMO · Atlas Market",
    "DEMO · Vertex Retail",
    "DEMO · NovaTech",
    "DEMO · Digital Avenue",
    "DEMO · Commerce Lab",
]

ITEMS = [
    ("Atlas 14 Laptop", "Northstar", "Laptops", "1199.00"),
    ("OrbitBook Air 13", "Orbit", "Laptops", "1049.00"),
    ("Meridian Pro 16", "Meridian", "Laptops", "1599.00"),
    ("VertexBook 15", "Vertex", "Laptops", "1299.00"),
    ("Nova Slim 14", "Nova", "Laptops", "899.00"),
    ("Digital Studio 16", "Digital", "Laptops", "1749.00"),
    ("CommerceBook X", "Commerce", "Laptops", "1399.00"),
    ("Pulse Wireless Headphones", "Pulse", "Audio", "229.00"),
    ("Orbit ANC Headphones", "Orbit", "Audio", "279.00"),
    ("Northstar 4K Monitor", "Northstar", "Displays", "499.00"),
    ("Meridian 27 Monitor", "Meridian", "Displays", "389.00"),
    ("Nova Pro Keyboard", "Nova", "Accessories", "129.00"),
    ("Vertex Wireless Mouse", "Vertex", "Accessories", "79.00"),
    ("Digital USB-C Dock", "Digital", "Accessories", "159.00"),
    ("Commerce Portable SSD", "Commerce", "Storage", "119.00"),
]


async def seed_demo_for_user(db: AsyncSession, user: User) -> None:
    existing = await db.scalar(select(MonitoringSource.id).where(MonitoringSource.user_id == user.id, MonitoringSource.source_type == "demo").limit(1))
    if existing:
        return
    now = utcnow()
    created_sources: list[MonitoringSource] = []
    for source_index, name in enumerate(SOURCES):
        entries = []
        for item_index in range(3):
            item = ITEMS[source_index * 3 + item_index]
            global_index = source_index * 3 + item_index + 1
            entries.append({
                "name": f"DEMO · {item[0]}",
                "brand": item[1],
                "category": item[2],
                "base_price": item[3],
                "availability": "in_stock",
                "url": f"https://demo-{source_index + 1}.marketpulse.invalid/products/{global_index}",
            })
        source = MonitoringSource(
            user_id=user.id,
            name=name,
            url=f"https://demo-{source_index + 1}.marketpulse.invalid/catalog",
            source_type="demo",
            description="სიმულირებული დაკვირვებები დემონსტრაციისთვის; რეალური საბაზრო მონაცემები არ არის.",
            configuration={"label": "SIMULATED", "demo_items": entries, "scenario": ["decrease", "increase", "volatile"][source_index % 3]},
            monitoring_interval=120,
            is_active=True,
            last_checked_at=now - timedelta(minutes=18),
            last_success_at=now - timedelta(minutes=18),
            last_execution_status="success",
            next_run_at=now + timedelta(minutes=102),
            created_at=now - timedelta(days=32),
        )
        db.add(source)
        created_sources.append(source)
    await db.flush()

    for index, item in enumerate(ITEMS):
        source_index = index // 3
        source = created_sources[source_index]
        name = f"DEMO · {item[0]}"
        base_price = Decimal(item[3])
        url = f"https://demo-{source_index + 1}.marketpulse.invalid/products/{index + 1}"
        product = Product(
            user_id=user.id,
            source_id=source.id,
            name=name,
            description="Simulated product data for the MarketPulse demonstration.",
            brand=item[1],
            category=item[2],
            product_url=url,
            current_price=base_price,
            currency="USD",
            availability="in_stock",
            is_active=True,
            is_demo=True,
            last_checked_at=now - timedelta(minutes=18),
            created_at=now - timedelta(days=32),
            updated_at=now - timedelta(minutes=18),
        )
        db.add(product)
        await db.flush()

        prices: list[Decimal] = []
        for day in range(31, -1, -1):
            if index % 3 == 0:
                multiplier = Decimal("1.00") - Decimal(day) * Decimal("0.0025")
            elif index % 3 == 1:
                multiplier = Decimal("1.00") + Decimal(day) * Decimal("0.0018")
            else:
                multiplier = Decimal("1.00") + Decimal("0.025") * Decimal("1" if day % 7 < 3 else "-1")
            price = (base_price * multiplier).quantize(Decimal("0.01"))
            prices.append(price)
            availability = "out_of_stock" if index % 5 == 0 and 12 <= day <= 15 else "in_stock"
            collected_at = now - timedelta(days=day)
            db.add(ProductSnapshot(
                product_id=product.id,
                source_id=source.id,
                price=price,
                currency="USD",
                availability=availability,
                product_name=name,
                description=product.description,
                brand=product.brand,
                url=url,
                image_url=None,
                collected_at=collected_at,
                is_demo=True,
            ))
        product.current_price = prices[-1]
        product.availability = "in_stock"
        old_price, current_price = prices[-8], prices[-1]
        if old_price != current_price:
            pct = percentage_change(old_price, current_price)
            previous = {"price": str(old_price), "currency": "USD"}
            current = {"price": str(current_price), "currency": "USD"}
            fingerprint = event_fingerprint(product.id, source.id, "price_changed", previous, current)
            db.add(ChangeEvent(
                user_id=user.id,
                product_id=product.id,
                source_id=source.id,
                event_type="price_changed",
                title=f"DEMO · Price changed: {name}",
                previous_value=previous,
                new_value=current,
                percentage_change=pct,
                severity=price_severity(pct),
                ai_status="unavailable",
                ai_analysis=None,
                fingerprint=fingerprint,
                is_demo=True,
                created_at=now - timedelta(days=7),
            ))
        if index % 5 == 0:
            previous, current = "in_stock", "out_of_stock"
            fingerprint = event_fingerprint(product.id, source.id, "availability_changed", previous, current)
            db.add(ChangeEvent(
                user_id=user.id,
                product_id=product.id,
                source_id=source.id,
                event_type="availability_changed",
                title=f"DEMO · Availability changed: {name}",
                previous_value=previous,
                new_value=current,
                severity="high",
                ai_status="unavailable",
                fingerprint=fingerprint,
                is_demo=True,
                created_at=now - timedelta(days=14),
            ))

    for source in created_sources:
        for offset in range(5):
            succeeded = offset != 3
            finished = now - timedelta(days=offset * 4 + 1, minutes=18)
            db.add(CollectionJob(
                user_id=user.id,
                source_id=source.id,
                status="succeeded" if succeeded else "failed",
                started_at=finished - timedelta(seconds=2),
                finished_at=finished,
                duration_ms=1800 if succeeded else 2400,
                http_status_code=200 if succeeded else None,
                records_collected=3 if succeeded else 0,
                retries=0 if succeeded else 2,
                error_category=None if succeeded else "simulated_timeout",
                error_message=None if succeeded else "DEMO · This failure is simulated for the health page.",
            ))

    report = AIReport(
        user_id=user.id,
        title="DEMO · Example report (simulated data)",
        period_start=now - timedelta(days=30),
        period_end=now,
        content={
            "executive_summary": "ეს არის დემონსტრაციისთვის შექმნილი სიმულირებული ანგარიში და არა Gemini-ის ანალიზი ან რეალური საბაზრო ფაქტი.",
            "importance": "low",
            "key_findings": [],
            "recommendations": ["დააკავშირეთ რეალური წყაროები და Gemini, რათა მიიღოთ მონაცემებზე დაფუძნებული ანალიზი."],
            "simulated": True,
        },
        data_sources=[source.name for source in created_sources],
        model="SIMULATED_SAMPLE_NOT_AI",
        is_demo=True,
        created_at=now - timedelta(hours=1),
    )
    db.add(report)
    await db.commit()

