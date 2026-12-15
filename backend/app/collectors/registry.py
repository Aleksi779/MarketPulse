from app.collectors.api import APICollector
from app.collectors.base import BaseCollector
from app.collectors.demo import DemoCollector
from app.collectors.html import HTMLCollector
from app.collectors.rss import RSSCollector


COLLECTORS: dict[str, BaseCollector] = {
    "api": APICollector(),
    "html": HTMLCollector(),
    "rss": RSSCollector(),
    "demo": DemoCollector(),
}


def collector_for(source_type: str) -> BaseCollector:
    try:
        return COLLECTORS[source_type]
    except KeyError as exc:
        raise ValueError(f"Unsupported source type: {source_type}") from exc

