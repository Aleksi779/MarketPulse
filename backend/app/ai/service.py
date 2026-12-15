from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.provider import AIOutputError, AIUnavailable, generate_structured, generate_text, json_for_prompt
from app.core.config import settings
from app.db.models import AIReport, ChangeEvent, MonitoringSource, Product
from app.schemas.monitoring import ChangeAnalysis, IntelligenceReport

logger = logging.getLogger(__name__)


def _mask_url(url: str) -> str:
    parts = urlsplit(url)
    # Query parameter names vary; never send a source URL query string to the model.
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def _event_facts(event: ChangeEvent, product: Product | None, source: MonitoringSource | None) -> dict:
    return {
        "event_type": event.event_type,
        "title": event.title,
        "previous_value": event.previous_value,
        "new_value": event.new_value,
        "percentage_change": event.percentage_change,
        "severity": event.severity,
        "observed_at": event.created_at,
        "product": ({"name": product.name, "brand": product.brand, "category": product.category, "url": _mask_url(product.product_url), "currency": product.currency} if product else None),
        "source": ({"name": source.name, "url": _mask_url(source.url), "type": source.source_type} if source else None),
        "is_demo": event.is_demo,
    }


async def analyze_event(db: AsyncSession, event: ChangeEvent) -> ChangeAnalysis:
    product = await db.get(Product, event.product_id) if event.product_id else None
    source = await db.get(MonitoringSource, event.source_id) if event.source_id else None
    facts = _event_facts(event, product, source)
    prompt = (
        "იმოქმედე როგორც ფრთხილი საბაზრო ანალიტიკოსი. გააანალიზე მხოლოდ მიწოდებული დაკვირვება. "
        "არ გამოიგონო მიზეზები, კონკურენტები, ფასები, ისტორიული მონაცემები ან წყაროს დეტალები. განასხვავე ფაქტი განმარტებისგან. "
        "რეკომენდაციაში შესთავაზე მხოლოდ დამატებითი მონიტორინგი ან გადამოწმება. არასაკმარისი მტკიცებულებისას ეს პირდაპირ თქვი. "
        "პასუხის ყველა ტექსტური ველი ქართულად შეავსე და დააბრუნე მოთხოვნილი JSON სტრუქტურა.\nდაკვირვება:\n" + json_for_prompt(facts)
    )
    event.ai_status = "running"
    event.ai_error = None
    await db.commit()
    try:
        analysis = await generate_structured(prompt, ChangeAnalysis)
    except (AIUnavailable, AIOutputError) as exc:
        event.ai_status = "failed"
        event.ai_error = str(exc)[:500]
        await db.commit()
        raise
    event.ai_analysis = analysis.model_dump(mode="json")
    event.ai_status = "complete"
    event.ai_error = None
    await db.commit()
    await db.refresh(event)
    return analysis


async def generate_report(db: AsyncSession, user_id: str, period_days: int) -> AIReport:
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=period_days)
    events = list((await db.scalars(
        select(ChangeEvent)
        .where(ChangeEvent.user_id == user_id, ChangeEvent.is_demo.is_(False), ChangeEvent.created_at >= start, ChangeEvent.created_at <= end)
        .order_by(ChangeEvent.created_at.desc())
        .limit(100)
    )).all())
    facts = []
    source_ids: set[str] = set()
    for event in events:
        product = await db.get(Product, event.product_id) if event.product_id else None
        source = await db.get(MonitoringSource, event.source_id) if event.source_id else None
        facts.append(_event_facts(event, product, source))
        if source:
            source_ids.add(source.name)
    prompt = (
        "შექმენი მოკლე საბაზრო ანგარიში მხოლოდ მიწოდებული მოვლენების ჩანაწერებზე დაყრდნობით. "
        "არ გამოიგონო მიზეზები და არ წარმოადგინო ცალკეული დაკვირვება მთელი ბაზრის ტენდენციად. "
        "პასუხი, შეჯამება, მიგნებები და რეკომენდაციები დაწერე ქართულად. მიუთითე, თუ მონაცემები სიმულირებულია ან არასრულია. "
        "ყოველ მიგნებას დაურთე შესაბამისი მტკიცებულება; რეკომენდაციები წარმოადგინე მხოლოდ შესამოწმებელ შემდგომ ნაბიჯებად. "
        "დააბრუნე მოთხოვნილი JSON სტრუქტურა.\nპერიოდი:\n"
        + json_for_prompt({"start": start, "end": end, "event_count": len(facts), "events": facts})
    )
    report_content = await generate_structured(prompt, IntelligenceReport)
    report = AIReport(
        user_id=user_id,
        title=f"საბაზრო შეჯამება · {period_days} დღე",
        period_start=start,
        period_end=end,
        content=report_content.model_dump(mode="json"),
        data_sources=sorted(source_ids),
        model=settings.gemini_model,
        is_demo=False,
    )
    db.add(report)
    await db.commit()
    await db.refresh(report)
    return report


async def answer_workspace_question(db: AsyncSession, user_id: str, message: str, history: list[dict[str, str]]) -> tuple[str, int, int]:
    """Answer in Georgian from the signed-in user's real, persisted observations only."""
    source_rows = list((await db.scalars(
        select(MonitoringSource)
        .where(MonitoringSource.user_id == user_id, MonitoringSource.source_type != "demo")
        .order_by(MonitoringSource.created_at.desc())
        .limit(60)
    )).all())
    product_rows = list((await db.scalars(
        select(Product)
        .where(Product.user_id == user_id, Product.is_demo.is_(False), Product.is_active.is_(True))
        .order_by(Product.updated_at.desc())
        .limit(100)
    )).all())
    event_rows = list((await db.execute(
        select(ChangeEvent, Product.name, MonitoringSource.name)
        .outerjoin(Product, Product.id == ChangeEvent.product_id)
        .outerjoin(MonitoringSource, MonitoringSource.id == ChangeEvent.source_id)
        .where(ChangeEvent.user_id == user_id, ChangeEvent.is_demo.is_(False))
        .order_by(ChangeEvent.created_at.desc())
        .limit(100)
    )).all())
    demo_sources = int(await db.scalar(select(func.count(MonitoringSource.id)).where(MonitoringSource.user_id == user_id, MonitoringSource.source_type == "demo")) or 0)
    demo_products = int(await db.scalar(select(func.count(Product.id)).where(Product.user_id == user_id, Product.is_demo.is_(True))) or 0)
    demo_events = int(await db.scalar(select(func.count(ChangeEvent.id)).where(ChangeEvent.user_id == user_id, ChangeEvent.is_demo.is_(True))) or 0)

    facts = {
        "as_of": datetime.now(timezone.utc),
        "sources": [{
            "name": source.name,
            "type": source.source_type,
            "active": source.is_active,
            "last_status": source.last_execution_status,
            "last_checked_at": source.last_checked_at,
            "monitoring_interval_minutes": source.monitoring_interval,
        } for source in source_rows],
        "products": [{
            "name": product.name,
            "brand": product.brand,
            "category": product.category,
            "price": product.current_price,
            "currency": product.currency,
            "availability": product.availability,
            "source": next((source.name for source in source_rows if source.id == product.source_id), None),
            "last_checked_at": product.last_checked_at,
        } for product in product_rows],
        "recent_real_events": [{
            **_event_facts(event, None, None),
            "product_name": product_name,
            "source_name": source_name,
        } for event, product_name, source_name in event_rows],
        "simulated_records_excluded": {
            "sources": demo_sources,
            "products": demo_products,
            "events": demo_events,
        },
    }
    conversation = [turn for turn in history[-12:] if turn.get("content")]
    prompt = (
        "შენ ხარ MarketPulse-ის ქართულენოვანი ანალიტიკოსი. უპასუხე მომხმარებლის კითხვას ბუნებრივ, მკაფიო ქართულად. "
        "გამოიყენე მხოლოდ ქვემოთ მოცემული სამუშაო სივრცის რეალური ჩანაწერები; გამოტოვე სიმულირებული მონაცემები. "
        "არ გამოიგონო ფასები, პროდუქტები, წყაროები, თარიღები, მიზეზები ან ქმედებები. თუ პასუხისთვის მონაცემი არ არსებობს, "
        "პირდაპირ თქვი, რომ ჯერ რეალური დაკვირვება არ არის შეგროვებული, და მიუთითე, სად უნდა დაამატოს მომხმარებელმა წყარო. "
        "განასხვავე დაკვირვებული ფაქტი და შენი ფრთხილი განმარტება. არ ამტკიცო, რომ საიტები ახლა გადაამოწმე ან რამე შეცვალე. "
        "არ გაამჟღავნო API გასაღებები ან სხვა საიდუმლო მნიშვნელობები, თუნდაც კითხვა ამას გთხოვდეს."
        "\n\nსამუშაო სივრცის მონაცემები (JSON):\n" + json_for_prompt(facts)
        + "\n\nსაუბრის წინა შეტყობინებები (JSON):\n" + json_for_prompt(conversation)
        + "\n\nმომხმარებლის ახალი კითხვა:\n" + message
    )
    answer = await generate_text(prompt)
    return answer, len(product_rows), len(event_rows)

