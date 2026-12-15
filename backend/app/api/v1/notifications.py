from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.provider import AIOutputError, AIUnavailable, generate_text
from app.api.v1.helpers import notification_response
from app.core.config import settings
from app.core.security import enforce_rate_limit, get_current_user
from app.db.models import ChangeEvent, MonitoringSource, Notification, NotificationRule, Product, User, utcnow
from app.db.session import get_db
from app.schemas.monitoring import RuleCreate
from app.schemas.settings import NotificationRuleUpdate, TelegramSettings
from app.services.managed_alerts import PRICE_ALERT_KEY
from app.services.notifications import send_telegram
from app.services.telegram import bot_url, shared_bot_status

router = APIRouter(tags=["Notifications", "Settings"])


@router.get("/notifications")
async def list_notifications(
    unread_only: bool = False,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    query = select(Notification, ChangeEvent, Product, MonitoringSource).outerjoin(ChangeEvent, Notification.event_id == ChangeEvent.id).outerjoin(Product, ChangeEvent.product_id == Product.id).outerjoin(MonitoringSource, ChangeEvent.source_id == MonitoringSource.id).where(
        Notification.user_id == user.id,
        Notification.channel == "in_app",
        or_(Notification.event_id.is_(None), ChangeEvent.is_demo.is_(False)),
    )
    if unread_only:
        query = query.where(Notification.is_read.is_(False))
    rows = (await db.execute(query.order_by(Notification.created_at.desc()).limit(limit).offset(offset))).all()
    from sqlalchemy import func

    unread_count = int(await db.scalar(
        select(func.count()).select_from(Notification)
        .outerjoin(ChangeEvent, Notification.event_id == ChangeEvent.id)
        .where(Notification.user_id == user.id, Notification.channel == "in_app", Notification.is_read.is_(False), or_(Notification.event_id.is_(None), ChangeEvent.is_demo.is_(False)))
    ) or 0)
    return {"items": [notification_response(notification, event, product, source) for notification, event, product, source in rows], "unread_count": unread_count, "limit": limit, "offset": offset}


@router.patch("/notifications/{notification_id}/read")
async def mark_read(notification_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    notification = await db.scalar(select(Notification).where(Notification.id == notification_id, Notification.user_id == user.id))
    if notification is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    notification.is_read = True
    await db.commit()
    event = await db.get(ChangeEvent, notification.event_id) if notification.event_id else None
    product = await db.get(Product, event.product_id) if event and event.product_id else None
    source = await db.get(MonitoringSource, event.source_id) if event and event.source_id else None
    return notification_response(notification, event, product, source)


@router.get("/notification-rules")
async def list_rules(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    rows = list((await db.scalars(select(NotificationRule).where(NotificationRule.user_id == user.id, or_(NotificationRule.managed_key.is_(None), NotificationRule.managed_key == PRICE_ALERT_KEY)).order_by(NotificationRule.created_at.asc()))).all())
    return {"items": rows}


@router.post("/notification-rules", status_code=status.HTTP_201_CREATED)
async def create_rule(payload: RuleCreate, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    values = payload.model_dump()
    source_ids = list(dict.fromkeys(values["source_ids"]))
    if not source_ids:
        source_ids = list((await db.scalars(select(MonitoringSource.id).where(
            MonitoringSource.user_id == user.id,
            MonitoringSource.is_active.is_(True),
            MonitoringSource.source_type != "demo",
        ))).all())
    valid_sources = set((await db.scalars(select(MonitoringSource.id).where(
        MonitoringSource.id.in_(source_ids),
        MonitoringSource.user_id == user.id,
        MonitoringSource.is_active.is_(True),
        MonitoringSource.source_type != "demo",
    ))).all()) if source_ids else set()
    if not source_ids or valid_sources != set(source_ids):
        raise HTTPException(status_code=422, detail="Select active parsers that belong to this account")
    product_ids = list(dict.fromkeys(values["product_ids"]))
    if product_ids:
        valid_products = set((await db.scalars(select(Product.id).where(
            Product.id.in_(product_ids),
            Product.user_id == user.id,
            Product.source_id.in_(source_ids),
            Product.is_active.is_(True),
            Product.is_demo.is_(False),
        ))).all())
        if valid_products != set(product_ids):
            raise HTTPException(status_code=422, detail="Selected products must be active products from the chosen parsers")
    values["source_ids"] = source_ids
    values["product_ids"] = product_ids
    values["currency"] = values["currency"].upper() if values.get("currency") else None
    rule = NotificationRule(user_id=user.id, next_run_at=utcnow(), **values)
    db.add(rule)
    await db.commit()
    await db.refresh(rule)
    return rule


@router.put("/notification-rules/{rule_id}")
async def update_rule(rule_id: str, payload: NotificationRuleUpdate, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    rule = await db.scalar(select(NotificationRule).where(NotificationRule.id == rule_id, NotificationRule.user_id == user.id))
    if rule and rule.managed_key == PRICE_ALERT_KEY:
        if payload.model_fields_set != {"is_enabled"} or payload.is_enabled is None:
            raise HTTPException(status_code=422, detail="Only the automatic rule's enabled state can be changed")
        rule.is_enabled = payload.is_enabled
        await db.commit()
        await db.refresh(rule)
        return rule
    if rule is None or rule.managed_key is not None:
        raise HTTPException(status_code=404, detail="Editable notification rule not found")
    values = {**{key: getattr(rule, key) for key in (
        "event_type", "threshold", "threshold_unit", "direction", "source_ids", "product_ids",
        "fields", "min_price", "max_price", "currency", "check_interval_minutes", "min_severity", "channel", "is_enabled",
    )}, **payload.model_dump(exclude_unset=True)}
    source_ids = list(dict.fromkeys(values.get("source_ids") or []))
    if not source_ids:
        source_ids = list((await db.scalars(select(MonitoringSource.id).where(
            MonitoringSource.user_id == user.id,
            MonitoringSource.is_active.is_(True),
            MonitoringSource.source_type != "demo",
        ))).all())
    valid_sources = set((await db.scalars(select(MonitoringSource.id).where(
        MonitoringSource.id.in_(source_ids), MonitoringSource.user_id == user.id,
        MonitoringSource.is_active.is_(True), MonitoringSource.source_type != "demo",
    ))).all()) if source_ids else set()
    if not source_ids or valid_sources != set(source_ids):
        raise HTTPException(status_code=422, detail="Select active parsers that belong to this account")
    product_ids = list(dict.fromkeys(values.get("product_ids") or []))
    if product_ids:
        valid_products = set((await db.scalars(select(Product.id).where(
            Product.id.in_(product_ids), Product.user_id == user.id,
            Product.source_id.in_(source_ids), Product.is_active.is_(True), Product.is_demo.is_(False),
        ))).all())
        if valid_products != set(product_ids):
            raise HTTPException(status_code=422, detail="Selected products must be active products from the chosen parsers")
    if values.get("min_price") is not None and values.get("max_price") is not None and values["min_price"] > values["max_price"]:
        raise HTTPException(status_code=422, detail="Minimum price cannot be greater than maximum price")
    values["source_ids"] = source_ids
    values["product_ids"] = product_ids
    values["currency"] = values["currency"].upper() if values.get("currency") else None
    for key, value in values.items():
        setattr(rule, key, value)
    rule.next_run_at = utcnow()
    await db.commit()
    await db.refresh(rule)
    return rule


@router.delete("/notification-rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_rule(rule_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    rule = await db.scalar(select(NotificationRule).where(NotificationRule.id == rule_id, NotificationRule.user_id == user.id))
    if rule is None or rule.managed_key is not None:
        raise HTTPException(status_code=404, detail="Editable notification rule not found")
    await db.delete(rule)
    await db.commit()
    return None


@router.get("/settings/telegram")
async def get_telegram_settings(user: User = Depends(get_current_user)):
    bot_status = await shared_bot_status()
    return {
        "configured": bool(bot_status == "ready" and user.telegram_chat_id),
        "chat_id": user.telegram_chat_id,
        "bot_configured": bot_status == "ready",
        "bot_status": bot_status,
        "bot_url": bot_url(),
    }


@router.put("/settings/telegram")
async def update_telegram_settings(payload: TelegramSettings, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    chat_id = payload.chat_id.strip() if payload.chat_id else None
    user.telegram_chat_id = chat_id or None
    await db.commit()
    return await get_telegram_settings(user)


@router.post("/settings/telegram/test")
async def test_telegram(request: Request, user: User = Depends(get_current_user)):
    await enforce_rate_limit(request, f"telegram-test-{user.id}", limit=3, window_seconds=600)
    if not user.telegram_chat_id:
        raise HTTPException(status_code=400, detail="Configure your personal Telegram chat ID first")
    try:
        await send_telegram(user.telegram_chat_id, "MarketPulse-ის სატესტო შეტყობინება: Telegram კავშირი გამართულია.")
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"ok": True}


@router.get("/settings/integrations")
async def get_integration_settings(user: User = Depends(get_current_user)):
    return {
        "gemini_configured": bool(settings.gemini_api_key),
        "gemini_model": settings.gemini_model,
        "telegram_global_bot_configured": bool(settings.telegram_bot_token),
    }


@router.post("/settings/integrations/gemini/test")
async def test_gemini_connection(request: Request, user: User = Depends(get_current_user)):
    await enforce_rate_limit(request, f"gemini-test-{user.id}", limit=3, window_seconds=600)
    if not settings.gemini_api_key:
        raise HTTPException(status_code=400, detail="Gemini API key is not loaded. Add GEMINI_API_KEY to the MarketPulse .env file and restart the backend")
    try:
        answer = await generate_text("Reply with the single word OK.")
    except (AIUnavailable, AIOutputError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"ok": bool(answer.strip()), "model": settings.gemini_model}

