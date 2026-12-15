from __future__ import annotations

import logging
from decimal import Decimal, InvalidOperation

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.services.telegram import shared_bot_status
from app.services.managed_alerts import PRICE_ALERT_KEY
from app.db.models import ChangeEvent, CollectionJob, MonitoringSource, Notification, NotificationRule, Product, User

logger = logging.getLogger(__name__)
SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}


def _event_fields(event: ChangeEvent) -> set[str]:
    if event.event_type == "price_changed":
        return {"current_price"}
    if event.event_type == "availability_changed":
        return {"availability"}
    if event.event_type == "new_product":
        return {"__new_product__"}
    if event.event_type in {"source_failure", "source_recovered"}:
        return {"__source_status__"}
    previous = event.previous_value if isinstance(event.previous_value, dict) else {}
    current = event.new_value if isinstance(event.new_value, dict) else {}
    return {key for key in previous.keys() | current.keys() if previous.get(key) != current.get(key)}


def format_event_message(event: ChangeEvent, product: Product | None, source: MonitoringSource | None) -> str:
    parts = [event.title]
    if event.event_type == "price_changed":
        previous = event.previous_value if isinstance(event.previous_value, dict) else {}
        current = event.new_value if isinstance(event.new_value, dict) else {}
        parts.append(f"ძველი ფასი: {_format_price(previous.get('price'), previous.get('currency'))}")
        parts.append(f"ახალი ფასი: {_format_price(current.get('price'), current.get('currency'))}")
    elif event.previous_value is not None or event.new_value is not None:
        parts.append(f"მანამდე: {event.previous_value} · ახლა: {event.new_value}")
    if event.percentage_change is not None:
        parts.append(f"ცვლილება: {event.percentage_change:+.2f}%")
    if product:
        if event.event_type != "price_changed":
            parts.append(f"პროდუქტი: {product.name}")
    elif source:
        parts.append(f"წყარო: {source.name}")
    if event.ai_analysis and event.ai_analysis.get("summary"):
        parts.append(str(event.ai_analysis["summary"])[:500])
    return "\n".join(parts)[:3800]


def _format_price(value: object, currency: object) -> str:
    if value is None:
        return "უცნობია"
    try:
        amount = Decimal(str(value))
        formatted = f"{amount:,.2f}"
    except (InvalidOperation, TypeError, ValueError):
        formatted = str(value)
    return f"{formatted} {str(currency).strip()}".strip()


async def queue_event_notifications(db: AsyncSession, event: ChangeEvent) -> list[str]:
    if event.is_demo:
        return []
    user = await db.get(User, event.user_id)
    if not user:
        return []
    rules = list((await db.scalars(
        select(NotificationRule).where(NotificationRule.user_id == user.id, NotificationRule.is_enabled.is_(True))
    )).all())
    if not rules:
        return []
    job = await db.get(CollectionJob, event.job_id) if event.job_id else None
    product = await db.get(Product, event.product_id) if event.product_id else None
    source = await db.get(MonitoringSource, event.source_id) if event.source_id else None
    message = format_event_message(event, product, source)
    changed_fields = _event_fields(event)
    telegram_configured = bool(user.telegram_chat_id and await shared_bot_status() == "ready")
    requested_channels = ["in_app", "telegram"] if telegram_configured else ["in_app"]
    queued_ids: list[str] = []
    channels_added: set[str] = set()
    for rule in rules:
        if rule.event_type not in {event.event_type, "all"}:
            continue
        if rule.managed_key != PRICE_ALERT_KEY and job and job.notification_rule_ids is not None and rule.id not in job.notification_rule_ids:
            continue
        if SEVERITY_RANK.get(event.severity, 1) < SEVERITY_RANK.get(rule.min_severity, 1):
            continue
        if event.product_id:
            if rule.source_ids and event.source_id not in rule.source_ids:
                continue
            if rule.product_ids and event.product_id not in rule.product_ids:
                continue
        elif rule.source_ids and event.source_id not in rule.source_ids:
            continue
        if rule.product_ids and not event.product_id:
            continue
        selected_fields = set(rule.fields or [])
        if selected_fields and not selected_fields.intersection(changed_fields):
            continue
        if event.event_type == "price_changed":
            if not product:
                continue
            if selected_fields and "current_price" not in selected_fields:
                continue
            previous = event.previous_value if isinstance(event.previous_value, dict) else {}
            current = event.new_value if isinstance(event.new_value, dict) else {}
            try:
                old_price = Decimal(str(previous.get("price")))
                new_price = Decimal(str(current.get("price")))
            except (InvalidOperation, TypeError, ValueError):
                continue
            if rule.min_price is not None and new_price < rule.min_price:
                continue
            if rule.max_price is not None and new_price > rule.max_price:
                continue
            if rule.currency and str(current.get("currency", "")).upper() != rule.currency.upper():
                continue
            change = new_price - old_price
            if rule.direction == "increase" and change <= 0:
                continue
            if rule.direction == "decrease" and change >= 0:
                continue
            observed = abs(event.percentage_change or Decimal("0")) if rule.threshold_unit == "percent" else abs(change)
            if observed < rule.threshold:
                continue
        for channel in requested_channels:
            if channel in channels_added:
                continue
            existing = await db.scalar(select(Notification.id).where(Notification.event_id == event.id, Notification.channel == channel))
            if existing:
                continue
            delivery_status = "sent" if channel == "in_app" else ("queued" if telegram_configured else "unconfigured")
            notification = Notification(
                user_id=user.id,
                event_id=event.id,
                title=event.title,
                message=message,
                channel=channel,
                delivery_status=delivery_status,
            )
            db.add(notification)
            await db.flush()
            queued_ids.append(notification.id)
            channels_added.add(channel)
    return queued_ids


async def send_telegram(chat_id: str, text: str) -> None:
    status = await shared_bot_status()
    if status != "ready":
        raise RuntimeError("საერთო Telegram ბოტი სერვერზე გამართული არ არის. ადმინისტრატორმა უნდა გადაამოწმოს ბოტის გასაღები და კავშირი.")
    token = settings.telegram_bot_token
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=15, trust_env=False) as client:
            response = await client.post(url, json={"chat_id": chat_id, "text": text, "disable_web_page_preview": True})
    except httpx.TimeoutException as exc:
        raise RuntimeError("Telegram-ის სერვერზე კავშირის დრო ამოიწურა. შეამოწმე ინტერნეტი და სცადე ხელახლა.") from exc
    except httpx.HTTPError as exc:
        raise RuntimeError("Telegram-ის სერვერთან კავშირი ვერ დამყარდა. შეამოწმე ინტერნეტი ან firewall-ის წვდომა.") from exc

    try:
        payload = response.json()
    except ValueError as exc:
        raise RuntimeError(f"Telegram-მა წასაკითხი JSON პასუხი არ დააბრუნა (HTTP {response.status_code}).") from exc
    if not isinstance(payload, dict):
        raise RuntimeError(f"Telegram-მა მოულოდნელი პასუხი დააბრუნა (HTTP {response.status_code}).")
    if response.status_code < 400 and payload.get("ok") is True:
        return

    error_code = payload.get("error_code") or response.status_code
    try:
        numeric_error_code = int(error_code)
    except (TypeError, ValueError):
        numeric_error_code = response.status_code
    description = str(payload.get("description") or "").strip()
    normalized = description.casefold()
    if numeric_error_code == 401:
        message = "საერთო Telegram ბოტის გასაღები არასწორია ან გაუქმებულია. დაუკავშირდი ადმინისტრატორს."
    elif "blocked by the user" in normalized or "bot was blocked" in normalized:
        message = "Telegram-ში ეს ბოტი დაბლოკილია. გააუქმე დაბლოკვა და ბოტს /start გაუგზავნე."
    elif "can't send messages to the bot" in normalized or "cannot send messages to the bot" in normalized:
        message = "მითითებული chat ID სხვა Telegram ბოტს ეკუთვნის. Telegram ბოტს სხვა ბოტისთვის მიწერა არ შეუძლია. ჩასვი შენი პირადი ანგარიშის chat ID — არა BotFather-ის ან სხვა ბოტის ID — და ამავე ბოტს პირადი ანგარიშიდან /start გაუგზავნე."
    elif "chat not found" in normalized or "can't initiate conversation" in normalized or "cannot initiate conversation" in normalized:
        message = "Telegram-მა ამ ბოტისთვის ეს chat ვერ იპოვა. გახსენი იგივე ბოტი, დააჭირე /start-ს და პარამეტრებში გადაამოწმე chat ID."
    elif "not enough rights" in normalized or "not a member" in normalized or "administrator" in normalized:
        message = "ბოტს ამ ჯგუფში ან არხში გაგზავნის უფლება არ აქვს. დაამატე ბოტი და მიანიჭე შეტყობინების გამოქვეყნების უფლება."
    elif numeric_error_code == 429:
        parameters = payload.get("parameters") if isinstance(payload.get("parameters"), dict) else {}
        retry_after = parameters.get("retry_after")
        message = f"Telegram-მა მოთხოვნების სიხშირე შეზღუდა. სცადე {retry_after} წამში." if retry_after else "Telegram-მა მოთხოვნების სიხშირე შეზღუდა. ცოტა ხანში სცადე ხელახლა."
    elif description:
        message = f"Telegram-ის შეცდომა (კოდი {error_code}): {description[:240]}"
    else:
        message = f"Telegram-მა შეტყობინება უარყო (HTTP {response.status_code}, კოდი {error_code})."
    raise RuntimeError(message)


async def deliver_telegram_notifications(notification_ids: list[str]) -> None:
    if not notification_ids:
        return
    from app.db.session import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        rows = list((await db.scalars(select(Notification).where(Notification.id.in_(notification_ids)))).all())
        for row in rows:
            user = await db.get(User, row.user_id)
            if not user or not user.telegram_chat_id or not settings.telegram_bot_token:
                row.delivery_status = "unconfigured"
                continue
            try:
                await send_telegram(user.telegram_chat_id, row.message)
                row.delivery_status = "sent"
            except Exception as exc:
                row.delivery_status = "failed"
                logger.warning("Telegram notification delivery failed", extra={"event_id": row.event_id, "reason": str(exc)[:300]})
        await db.commit()

