from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.collectors.base import CollectionError

MAX_PAGINATION_PAGES = 100


@dataclass(frozen=True, slots=True)
class PaginationPlan:
    parameter: str
    start: int
    max_pages: int
    omit_first_parameter: bool = False


def pagination_plan(configuration: dict) -> PaginationPlan | None:
    value = configuration.get("pagination")
    if not isinstance(value, dict) or not value.get("enabled"):
        return None

    parameter = str(value.get("parameter") or value.get("param") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.~-]{1,80}", parameter):
        raise CollectionError("Pagination is enabled, but its query parameter name is missing or invalid", "invalid_pagination")
    try:
        start = int(value.get("start", 1))
        max_pages = MAX_PAGINATION_PAGES if value.get("all_pages") else int(value.get("max_pages", 1))
    except (TypeError, ValueError) as exc:
        raise CollectionError("Pagination start and page count must be whole numbers", "invalid_pagination") from exc
    if start < 0 or start > 1_000_000 or not 1 <= max_pages <= MAX_PAGINATION_PAGES:
        raise CollectionError("Pagination must start at 0 or greater and request at most 100 pages", "invalid_pagination")
    omit_first_parameter = value.get("omit_first_parameter", False)
    if not isinstance(omit_first_parameter, bool):
        raise CollectionError("pagination.omit_first_parameter must be a boolean", "invalid_pagination")
    return PaginationPlan(parameter=parameter, start=start, max_pages=max_pages, omit_first_parameter=omit_first_parameter)


def first_page_url(url: str, parameter: str, extra_params: dict | None = None) -> str:
    """Build the site's default listing URL without its explicit page parameter."""
    parts = urlsplit(url)
    configured = [(str(key), str(value)) for key, value in (extra_params or {}).items()]
    configured_keys = {key for key, _ in configured}
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key != parameter and key not in configured_keys
    ]
    query.extend((key, value) for key, value in configured if key != parameter)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query, doseq=True), parts.fragment))


def page_url(url: str, parameter: str, page_number: int, extra_params: dict | None = None) -> str:
    """Replace one paging query value while preserving source filters and parameters."""
    parts = urlsplit(url)
    configured = [(str(key), str(value)) for key, value in (extra_params or {}).items()]
    configured_keys = {key for key, _ in configured}
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key != parameter and key not in configured_keys
    ]
    query.extend((key, value) for key, value in configured if key != parameter)
    query.append((parameter, str(page_number)))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query, doseq=True), parts.fragment))
