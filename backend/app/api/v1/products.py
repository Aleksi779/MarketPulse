from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, func, select
from sqlalchemy.sql import func as sql_func
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.helpers import event_response, product_response
from app.core.security import get_current_user
from app.core.ssrf import UnsafeTarget, validate_public_url
from app.db.models import ChangeEvent, MonitoringSource, Product, ProductSnapshot, User, utcnow
from app.db.session import get_db
from app.schemas.monitoring import ProductCreate, ProductUpdate, SnapshotResponse
from app.services.change_detection import event_fingerprint, percentage_change, price_severity
from app.services.notifications import deliver_telegram_notifications, queue_event_notifications

router = APIRouter(prefix="/products", tags=["Products"])


async def owned_product(db: AsyncSession, user: User, product_id: str) -> Product:
    product = await db.scalar(select(Product).where(Product.id == product_id, Product.user_id == user.id))
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return product


@router.get("")
async def list_products(
    search: str | None = Query(default=None, max_length=120),
    source_id: str | None = None,
    availability: str | None = None,
    category: str | None = None,
    active: bool | None = True,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    query = select(Product, MonitoringSource.name).join(MonitoringSource, Product.source_id == MonitoringSource.id).where(Product.user_id == user.id, Product.is_demo.is_(False))
    if active is not None:
        query = query.where(Product.is_active.is_(active))
    if source_id:
        query = query.where(Product.source_id == source_id)
    if availability:
        query = query.where(Product.availability == availability)
    if category:
        query = query.where(Product.category.ilike(f"%{category}%"))
    if search:
        query = query.where(Product.name.ilike(f"%{search.strip()}%"))
    total = await db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = (await db.execute(query.order_by(Product.source_published_at.desc().nullslast(), Product.source_position.asc().nullslast(), Product.updated_at.desc()).limit(limit).offset(offset))).all()
    product_ids = [product.id for product, _ in rows]
    previous_prices: dict[str, object] = {}
    if product_ids:
        ranked = select(
            ProductSnapshot.product_id.label("product_id"),
            ProductSnapshot.price.label("price"),
            sql_func.row_number().over(partition_by=ProductSnapshot.product_id, order_by=ProductSnapshot.collected_at.desc()).label("rank"),
        ).where(ProductSnapshot.product_id.in_(product_ids), ProductSnapshot.price.is_not(None)).subquery()
        latest_rows = (await db.execute(select(ranked.c.product_id, ranked.c.price, ranked.c.rank).where(ranked.c.rank <= 2).order_by(ranked.c.product_id, ranked.c.rank))).all()
        counts: dict[str, int] = {}
        for product_id, price, rank in latest_rows:
            counts[product_id] = counts.get(product_id, 0) + 1
            if counts[product_id] == 2:
                previous_prices[product_id] = price
    return {"items": [product_response(product, source_name, previous_prices.get(product.id)) for product, source_name in rows], "total": total, "limit": limit, "offset": offset}


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_product(payload: ProductCreate, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    source = await db.scalar(select(MonitoringSource).where(MonitoringSource.id == payload.source_id, MonitoringSource.user_id == user.id))
    if source is None:
        raise HTTPException(status_code=404, detail="Source not found")
    url = str(payload.product_url)
    if source.source_type != "demo":
        try:
            await validate_public_url(url)
        except UnsafeTarget as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if payload.image_url:
            try:
                await validate_public_url(str(payload.image_url))
            except UnsafeTarget as exc:
                raise HTTPException(status_code=422, detail=f"Image URL: {exc}") from exc
    duplicate = await db.scalar(select(Product.id).where(Product.source_id == source.id, Product.product_url == url))
    if duplicate:
        raise HTTPException(status_code=409, detail="This product URL is already monitored for this source")
    now = utcnow()
    product = Product(
        user_id=user.id,
        source_id=source.id,
        name=payload.name.strip(),
        description=payload.description,
        brand=payload.brand,
        category=payload.category,
        product_url=url,
        image_url=str(payload.image_url) if payload.image_url else None,
        current_price=payload.current_price,
        currency=payload.currency.upper(),
        availability=payload.availability,
        is_demo=source.source_type == "demo",
        last_checked_at=now if payload.current_price is not None else None,
    )
    db.add(product)
    await db.flush()
    if payload.current_price is not None:
        db.add(ProductSnapshot(
            product_id=product.id,
            source_id=source.id,
            price=payload.current_price,
            currency=product.currency,
            availability=product.availability,
            product_name=product.name,
            description=product.description,
            brand=product.brand,
            url=product.product_url,
            image_url=product.image_url,
            collected_at=now,
            is_demo=product.is_demo,
        ))
    await db.commit()
    await db.refresh(product)
    return product_response(product, source.name)


@router.delete("/by-source/{source_id}")
async def delete_source_products(source_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    source = await db.scalar(
        select(MonitoringSource.id).where(
            MonitoringSource.id == source_id,
            MonitoringSource.user_id == user.id,
        )
    )
    if source is None:
        raise HTTPException(status_code=404, detail="Source not found")
    deleted = await db.execute(
        delete(Product)
        .where(
            Product.source_id == source_id,
            Product.user_id == user.id,
            Product.is_demo.is_(False),
        )
        .returning(Product.id)
    )
    deleted_count = len(deleted.scalars().all())
    await db.commit()
    return {"deleted_count": deleted_count}


@router.get("/{product_id}")
async def get_product(product_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    product = await owned_product(db, user, product_id)
    source = await db.get(MonitoringSource, product.source_id)
    return product_response(product, source.name if source else None)


@router.put("/{product_id}")
async def update_product(product_id: str, payload: ProductUpdate, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    product = await owned_product(db, user, product_id)
    values = payload.model_dump(exclude_unset=True)
    source = await db.get(MonitoringSource, product.source_id)
    previous_price = product.current_price
    previous_currency = product.currency
    price_was_updated = "current_price" in values and values["current_price"] != product.current_price
    if values.get("product_url") is not None and source and source.source_type != "demo":
        try:
            await validate_public_url(str(values["product_url"]))
        except UnsafeTarget as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if values.get("image_url") is not None:
        try:
            await validate_public_url(str(values["image_url"]))
        except UnsafeTarget as exc:
            raise HTTPException(status_code=422, detail=f"Image URL: {exc}") from exc
    for key, value in values.items():
        if key in {"product_url", "image_url"} and value is not None:
            value = str(value)
        if key == "currency" and value:
            value = value.upper()
        setattr(product, key, value)
    product.updated_at = utcnow()
    notification_ids: list[str] = []
    if price_was_updated:
        product.last_checked_at = product.updated_at
        db.add(ProductSnapshot(
            product_id=product.id,
            source_id=product.source_id,
            price=product.current_price,
            currency=product.currency,
            availability=product.availability,
            product_name=product.name,
            description=product.description,
            brand=product.brand,
            url=product.product_url,
            image_url=product.image_url,
            collected_at=product.updated_at,
            is_demo=product.is_demo,
        ))
        if previous_price is not None and product.current_price is not None and not product.is_demo:
            previous = {"price": str(previous_price), "currency": previous_currency}
            current = {"price": str(product.current_price), "currency": product.currency}
            fingerprint = event_fingerprint(product.id, product.source_id, "price_changed", previous, current)
            existing = await db.scalar(select(ChangeEvent.id).where(ChangeEvent.fingerprint == fingerprint))
            if not existing:
                percentage = percentage_change(previous_price, product.current_price)
                event = ChangeEvent(
                    user_id=user.id,
                    product_id=product.id,
                    source_id=product.source_id,
                    event_type="price_changed",
                    title=f"ფასი შეიცვალა: {product.name}",
                    previous_value=previous,
                    new_value=current,
                    percentage_change=percentage,
                    severity=price_severity(percentage),
                    ai_status="pending",
                    fingerprint=fingerprint,
                    is_demo=False,
                )
                db.add(event)
                await db.flush()
                notification_ids = await queue_event_notifications(db, event)
    await db.commit()
    if notification_ids:
        await deliver_telegram_notifications(notification_ids)
    await db.refresh(product)
    source = await db.get(MonitoringSource, product.source_id)
    return product_response(product, source.name if source else None)


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_product(product_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    deleted = await db.execute(
        delete(Product)
        .where(Product.id == product_id, Product.user_id == user.id)
        .returning(Product.id)
    )
    if deleted.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="Product not found")
    await db.commit()
    return None


@router.get("/{product_id}/history")
async def product_history(
    product_id: str,
    days: int = Query(default=30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    product = await owned_product(db, user, product_id)
    cutoff = utcnow() - timedelta(days=days)
    rows = list((await db.scalars(
        select(ProductSnapshot)
        .where(ProductSnapshot.product_id == product.id, ProductSnapshot.collected_at >= cutoff, ProductSnapshot.is_demo.is_(False))
        .order_by(ProductSnapshot.collected_at.asc())
        .limit(5000)
    )).all())
    return {"items": [SnapshotResponse.model_validate(row) for row in rows], "product_id": product_id, "days": days}


@router.get("/{product_id}/events")
async def product_events(
    product_id: str,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    product = await owned_product(db, user, product_id)
    rows = (await db.execute(
        select(ChangeEvent, MonitoringSource.name)
        .outerjoin(MonitoringSource, ChangeEvent.source_id == MonitoringSource.id)
        .where(ChangeEvent.product_id == product.id, ChangeEvent.user_id == user.id, ChangeEvent.is_demo.is_(False))
        .order_by(ChangeEvent.created_at.desc()).limit(limit).offset(offset)
    )).all()
    return {"items": [event_response(event, product.name, source_name) for event, source_name in rows], "limit": limit, "offset": offset}

