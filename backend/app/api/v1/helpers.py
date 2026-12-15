from __future__ import annotations

from decimal import Decimal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.core.secrets import SECRET_TERMS
from app.db.models import ChangeEvent, CollectionJob, MonitoringSource, Notification, Product


def mask_url(url: str) -> str:
    parsed = urlsplit(url)
    params = parse_qsl(parsed.query, keep_blank_values=True)
    if not any(any(term in key.casefold() for term in SECRET_TERMS) for key, _ in params):
        return url
    query = [
        (key, "••••••" if any(term in key.casefold() for term in SECRET_TERMS) and value else value)
        for key, value in params
    ]
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query), ""))


def safe_configuration(config: dict) -> dict:
    def redact(value):
        if isinstance(value, dict):
            return {
                key: "••••••" if any(term in str(key).lower() for term in SECRET_TERMS) and item not in (None, "") else redact(item)
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [redact(item) for item in value]
        return value

    public = redact(config or {})
    headers = (config or {}).get("headers")
    if isinstance(headers, dict):
        public["headers"] = {key: "••••••" if value not in (None, "") else "" for key, value in headers.items()}
    return public


def source_response(source: MonitoringSource) -> dict:
    return {
        "id": source.id,
        "name": source.name,
        "url": mask_url(source.url),
        "source_type": source.source_type,
        "description": source.description,
        "configuration": safe_configuration(source.configuration),
        "monitoring_interval": source.monitoring_interval,
        "is_active": source.is_active,
        "last_checked_at": source.last_checked_at,
        "last_success_at": source.last_success_at,
        "last_execution_status": source.last_execution_status,
        "next_run_at": source.next_run_at,
        "created_at": source.created_at,
    }


def product_response(product: Product, source_name: str | None = None, previous_price=None) -> dict:
    change = None
    if previous_price is not None and product.current_price is not None and previous_price != 0:
        change = ((product.current_price - previous_price) / previous_price * 100).quantize(Decimal("0.01"))
    return {
        "id": product.id,
        "source_id": product.source_id,
        "source_name": source_name or (product.source.name if product.source else None),
        "name": product.name,
        "description": product.description,
        "brand": product.brand,
        "category": product.category,
        "product_url": product.product_url,
        "image_url": product.image_url,
        "current_price": product.current_price,
        "previous_price": previous_price,
        "price_change_percent": change,
        "currency": product.currency,
        "availability": product.availability,
        "source_published_at": product.source_published_at,
        "source_position": product.source_position,
        "is_active": product.is_active,
        "is_demo": product.is_demo,
        "last_checked_at": product.last_checked_at,
        "created_at": product.created_at,
        "updated_at": product.updated_at,
    }


def job_response(job: CollectionJob, source_name: str | None = None) -> dict:
    return {
        "id": job.id,
        "source_id": job.source_id,
        "source_name": source_name or (job.source.name if job.source else None),
        "status": job.status,
        "started_at": job.started_at,
        "finished_at": job.finished_at,
        "duration_ms": job.duration_ms,
        "http_status_code": job.http_status_code,
        "records_collected": job.records_collected,
        "retries": job.retries,
        "error_category": job.error_category,
        "error_message": job.error_message,
    }


def notification_response(
    notification: Notification,
    event: ChangeEvent | None = None,
    product: Product | None = None,
    source: MonitoringSource | None = None,
) -> dict:
    message = notification.message
    if event and event.event_type == "price_changed":
        from app.services.notifications import format_event_message

        message = format_event_message(event, product, source)
    return {
        "id": notification.id,
        "event_id": notification.event_id,
        "title": notification.title,
        "message": message,
        "channel": notification.channel,
        "is_read": notification.is_read,
        "delivery_status": notification.delivery_status,
        "created_at": notification.created_at,
    }


def _localized_event_title(event: ChangeEvent, product_name: str | None, source_name: str | None) -> str:
    item = product_name or source_name or "უცნობი ჩანაწერი"
    titles = {
        "price_changed": f"ფასი შეიცვალა: {item}",
        "availability_changed": f"ხელმისაწვდომობა შეიცვალა: {item}",
        "product_changed": f"პროდუქტის ინფორმაცია შეიცვალა: {item}",
        "source_failure": f"წყაროს შემოწმება ვერ შესრულდა: {item}",
        "source_recovered": f"წყარო აღდგა: {item}",
        "new_product": f"ახალი პროდუქტი: {item}",
    }
    return titles.get(event.event_type, event.title)


def event_response(event: ChangeEvent, product_name: str | None = None, source_name: str | None = None) -> dict:
    return {
        "id": event.id,
        "product_id": event.product_id,
        "source_id": event.source_id,
        "job_id": event.job_id,
        "product_name": product_name,
        "source_name": source_name,
        "event_type": event.event_type,
        "title": _localized_event_title(event, product_name, source_name),
        "previous_value": event.previous_value,
        "new_value": event.new_value,
        "percentage_change": event.percentage_change,
        "severity": event.severity,
        "ai_status": event.ai_status,
        "ai_analysis": event.ai_analysis,
        "ai_error": event.ai_error,
        "is_demo": event.is_demo,
        "created_at": event.created_at,
    }
