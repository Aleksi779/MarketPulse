from __future__ import annotations

import feedparser
from urllib.parse import urljoin

from app.collectors.base import BaseCollector, CollectionError, CollectorResult, NormalizedRecord
from app.collectors.http_utils import fetch_public
from app.collectors.normalize import normalize_text
from app.db.models import MonitoringSource


class RSSCollector(BaseCollector):
    async def collect(self, source: MonitoringSource) -> CollectorResult:
        response = await fetch_public(source.url, timeout=float((source.configuration or {}).get("timeout", 20)))
        feed = feedparser.parse(response.content)
        if getattr(feed, "bozo", False) and not feed.entries:
            raise CollectionError("The RSS feed could not be parsed", "parse_error", response.status_code, response.retries)
        records: list[NormalizedRecord] = []
        for entry in feed.entries[:2000]:
            title = normalize_text(entry.get("title"), 240)
            link = normalize_text(entry.get("link"), 2000)
            if not title or not link:
                continue
            description = normalize_text(entry.get("summary", entry.get("description", "")), 5000)
            records.append(NormalizedRecord(
                product_name=title,
                price=None,
                currency="USD",
                availability="unknown",
                url=urljoin(response.final_url, link),
                description=description,
            ))
        return CollectorResult(records=records, http_status_code=response.status_code, retries=response.retries)

