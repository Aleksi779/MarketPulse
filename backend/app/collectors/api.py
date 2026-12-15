from __future__ import annotations

import asyncio
import json
from urllib.parse import urljoin

from app.collectors.base import BaseCollector, CollectionError, CollectorResult, NormalizedRecord
from app.collectors.http_utils import fetch_public
from app.collectors.normalize import normalize_availability, normalize_currency, normalize_price, normalize_text
from app.collectors.pagination import first_page_url, page_url, pagination_plan
from app.db.models import MonitoringSource


def value_at(payload, path: str):
    if not path:
        return payload
    current = payload
    for part in path.split("."):
        if isinstance(current, list):
            try:
                current = current[int(part)]
            except (ValueError, IndexError):
                return None
        elif isinstance(current, dict):
            current = current.get(part)
        else:
            return None
    return current


class APICollector(BaseCollector):
    async def collect(self, source: MonitoringSource) -> CollectorResult:
        config = source.configuration or {}
        plan = pagination_plan(config)
        max_pages = plan.max_pages if plan else 1
        query_params = config.get("query_params", {}) if isinstance(config.get("query_params", {}), dict) else {}
        items_path = config.get("items_path", "")
        mapping = {
            "name": "name",
            "price": "price",
            "currency": "currency",
            "availability": "availability",
            "url": "url",
            "description": "description",
            "brand": "brand",
            "category": "category",
            "image_url": "image_url",
            **(config.get("field_mapping") or {}),
        }
        records: list[NormalizedRecord] = []
        seen_urls: set[str] = set()
        seen_page_signatures: set[tuple[str, ...]] = set()
        omit_first_parameter_detected = False
        retries = 0
        status_code = None
        for page_index in range(max_pages):
            current_url = (
                first_page_url(source.url, plan.parameter, query_params) if plan and plan.omit_first_parameter and page_index == 0 else
                page_url(source.url, plan.parameter, plan.start + page_index, query_params) if plan else source.url
            )
            if page_index:
                await asyncio.sleep(0.25)
            try:
                result = await fetch_public(
                    current_url,
                    headers=config.get("headers", {}),
                    params=None if plan else query_params,
                    timeout=float(config.get("timeout", 20)),
                )
            except CollectionError as exc:
                if page_index == 0 and plan and plan.start == 1 and not plan.omit_first_parameter and exc.status_code in {404, 500}:
                    try:
                        result = await fetch_public(
                            first_page_url(source.url, plan.parameter, query_params),
                            headers=config.get("headers", {}),
                            timeout=float(config.get("timeout", 20)),
                        )
                        omit_first_parameter_detected = True
                    except CollectionError:
                        raise
                elif page_index > 0 and exc.status_code in {404, 410}:
                    break
                else:
                    raise
            status_code = result.status_code
            retries += result.retries
            try:
                data = json.loads(result.content)
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                raise CollectionError("API response was not valid JSON", "invalid_json", result.status_code, retries) from exc
            rows = value_at(data, str(items_path)) if items_path else data
            if isinstance(rows, dict):
                rows = [rows]
            if not isinstance(rows, list):
                raise CollectionError("API response did not contain a list or object", "invalid_shape", result.status_code, retries)
            if not rows:
                if page_index == 0:
                    update = None
                    if omit_first_parameter_detected:
                        pagination_config = config.get("pagination") if isinstance(config.get("pagination"), dict) else {}
                        update = {"pagination": {**pagination_config, "omit_first_parameter": True}}
                    return CollectorResult(records=[], http_status_code=status_code, retries=retries, configuration_update=update)
                break

            page_records: list[NormalizedRecord] = []
            for row in rows[:2000]:
                if not isinstance(row, dict):
                    continue
                raw_price = value_at(row, str(mapping["price"]))
                raw_currency = value_at(row, str(mapping["currency"]))
                name = normalize_text(value_at(row, str(mapping["name"])), 240)
                if not name:
                    continue
                raw_url = normalize_text(value_at(row, str(mapping["url"])), 2000)
                page_records.append(NormalizedRecord(
                    product_name=name,
                    price=normalize_price(raw_price),
                    currency=normalize_currency(raw_currency, raw_price),
                    availability=normalize_availability(value_at(row, str(mapping["availability"]))),
                    url=urljoin(source.url, raw_url) if raw_url else source.url,
                    description=normalize_text(value_at(row, str(mapping["description"])), 5000),
                    brand=normalize_text(value_at(row, str(mapping["brand"])), 120),
                    category=normalize_text(value_at(row, str(mapping["category"])), 120),
                    image_url=normalize_text(value_at(row, str(mapping["image_url"])), 2000) or None,
                ))
            if not page_records:
                if page_index == 0:
                    update = None
                    if omit_first_parameter_detected:
                        pagination_config = config.get("pagination") if isinstance(config.get("pagination"), dict) else {}
                        update = {"pagination": {**pagination_config, "omit_first_parameter": True}}
                    return CollectorResult(records=[], http_status_code=status_code, retries=retries, configuration_update=update)
                break
            signature = tuple(sorted({str(record.url) for record in page_records}))
            if signature and signature in seen_page_signatures:
                break
            seen_page_signatures.add(signature)
            page_new_records = []
            for record in page_records:
                record_url = str(record.url)
                if record_url in seen_urls:
                    continue
                seen_urls.add(record_url)
                page_new_records.append(record)
            if page_index > 0 and not page_new_records:
                break
            records.extend(page_new_records)
        configuration_update = None
        if omit_first_parameter_detected:
            pagination_config = config.get("pagination") if isinstance(config.get("pagination"), dict) else {}
            configuration_update = {"pagination": {**pagination_config, "omit_first_parameter": True}}
        return CollectorResult(records=records, http_status_code=status_code, retries=retries, configuration_update=configuration_update)

