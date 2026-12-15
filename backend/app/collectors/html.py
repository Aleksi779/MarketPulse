from __future__ import annotations

import asyncio
import json
import logging
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup, NavigableString, Tag
from soupsieve import SelectorSyntaxError

from app.collectors.base import BaseCollector, CollectionError, CollectorResult, NormalizedRecord
from app.collectors.http_utils import SafeFetch, fetch_public
from app.collectors.normalize import normalize_availability, normalize_currency, normalize_price, normalize_source_date, normalize_text, sort_by_source_date
from app.collectors.pagination import first_page_url, page_url, pagination_plan
from app.db.models import MonitoringSource

logger = logging.getLogger(__name__)


def _select_one(root: BeautifulSoup | Tag, selector: str) -> Tag | None:
    if not selector:
        return None
    attribute = None
    if "::attr(" in selector and selector.endswith(")"):
        selector, attribute = selector.rsplit("::attr(", 1)
        attribute = attribute[:-1].strip()
    try:
        element = root.select_one(selector)
    except SelectorSyntaxError as exc:
        raise CollectionError("The configured CSS selector is invalid", "invalid_selector") from exc
    if element is not None and attribute:
        # A tiny proxy isn't needed: the caller reads the attribute via this helper.
        return _AttributeTag(element, attribute)  # type: ignore[return-value]
    return element


class _AttributeTag:
    def __init__(self, element: Tag, attribute: str):
        self.element = element
        self.attribute = attribute


def _selector_text(root: BeautifulSoup | Tag, selector: str, max_length: int = 5000) -> str:
    element = _select_one(root, selector)
    if element is None:
        return ""
    if isinstance(element, _AttributeTag):
        value = element.element.get(element.attribute)
    else:
        value = _element_text_value(element)
    return normalize_text(value, max_length)


def _element_text_value(element: Tag) -> str:
    return (
        element.get("content") if element.name == "meta" else
        element.get("datetime") if element.name == "time" else
        element.get("value") if element.name == "input" else
        next((element.get(key) for key in ("data-src", "data-original", "src") if element.get(key)), "") if element.name in {"img", "source"} else
        next((element.get(key) for key in ("datetime", "content", "data-date", "data-time", "data-timestamp") if element.get(key)), element.get_text(" ", strip=True))
    )


def _selector_text_for_item(soup: BeautifulSoup, item: Tag, selector: str, max_length: int = 5000) -> str:
    """Read either a card-relative or a fully page-scoped selector for this card."""
    if not selector:
        return ""
    value = _selector_text(item, selector, max_length)
    if value:
        return value
    css = selector
    attribute = None
    if "::attr(" in css and css.endswith(")"):
        css, attribute = css.rsplit("::attr(", 1)
        attribute = attribute[:-1].strip()
    try:
        nodes = soup.select(css, limit=200)
    except SelectorSyntaxError as exc:
        raise CollectionError("The configured CSS selector is invalid", "invalid_selector") from exc
    for node in nodes:
        if node is item or item in node.parents:
            raw = node.get(attribute) if attribute else _element_text_value(node)
            text = normalize_text(raw, max_length)
            if text:
                return text
    return ""


def _price_for_item(soup: BeautifulSoup, item: Tag, selector: str) -> str:
    if not selector:
        return extract_price_text(item)
    css = selector
    attribute = None
    if "::attr(" in css and css.endswith(")"):
        css, attribute = css.rsplit("::attr(", 1)
        attribute = attribute[:-1].strip()
    try:
        nodes = soup.select(css, limit=200)
    except SelectorSyntaxError as exc:
        raise CollectionError("The configured CSS selector is invalid", "invalid_selector") from exc
    for node in nodes:
        if node is not item and item not in node.parents:
            continue
        if attribute:
            value = normalize_text(node.get(attribute), 120)
        else:
            value = _price_node_text(node, soup)
        if _valid_price_text(value):
            return value
    # A configured price selector is authoritative; don't substitute a different
    # price elsewhere in the card when it fails to match.
    return ""


_PRICE_AMOUNT = re.compile(
    r"(?<!\w)\d{1,3}(?:(?:[.,]\d{3})|(?:[\s\u00a0]\d{3}))+(?:[.,]\d{1,2})?(?!\w)|(?<!\w)\d+(?:[.,]\d{1,2})?(?!\w)"
)
_PRICE_ATTRIBUTES = (
    "data-current-price", "data-sale-price", "data-product-price", "data-price",
    "data-price-amount", "data-amount", "content", "value", "aria-label",
)
_PRICE_SELECTORS = (
    'meta[itemprop="price"]',
    'meta[property="product:price:amount"]',
    'meta[property="og:price:amount"]',
    '[itemprop="price"]',
    "[data-current-price]", "[data-sale-price]", "[data-product-price]", "[data-price]",
    '[class*="current-price" i]', '[class*="sale-price" i]', '[class*="final-price" i]',
    '[class*="special-price" i]', '[class*="product-price" i]',
    '[class*="price-current" i]', '[class*="price-sale" i]',
    '.price ins', 'ins[class*="price" i]',
    '[class*="price" i]', '[id*="price" i]', '[class*="amount" i]',
)
_OLD_PRICE_MARKER = re.compile(r"(^|[-_\s])(old|was|previous|original|compare|strikethrough|strike)([-_\s]|$)", re.I)


def _valid_price_text(value: object) -> bool:
    text = normalize_text(value, 120)
    if not text or "%" in text or len(_PRICE_AMOUNT.findall(text)) != 1:
        return False
    return normalize_price(text) is not None


def _is_old_price_node(node: Tag, root: BeautifulSoup | Tag) -> bool:
    current: Tag | None = node
    while isinstance(current, Tag):
        metadata = " ".join(str(value) for value in (current.get("class", []), current.get("id", "")))
        if current.name in {"del", "s"} or _OLD_PRICE_MARKER.search(metadata):
            return True
        if current is root:
            break
        current = current.parent if isinstance(current.parent, Tag) else None
    return False


def _price_node_text(node: Tag, root: BeautifulSoup | Tag) -> str:
    if _is_old_price_node(node, root):
        return ""
    for attribute in _PRICE_ATTRIBUTES:
        value = node.get(attribute)
        if value and _valid_price_text(value):
            return normalize_text(value, 120)

    for child in node.select('ins, [itemprop="price"], [data-current-price], [data-sale-price], [data-product-price], [data-price]'):
        value = _price_node_text(child, root)
        if value:
            return value

    parts: list[str] = []
    for part in node.descendants:
        if not isinstance(part, NavigableString) or not str(part).strip():
            continue
        parent = part.parent
        if isinstance(parent, Tag) and _is_old_price_node(parent, root):
            continue
        parts.append(str(part))
    text = normalize_text(" ".join(parts), 120)
    return text if _valid_price_text(text) else ""


def extract_price_text(root: BeautifulSoup | Tag, selector: str = "", *, fallback: bool = True) -> str:
    """Read a price from a configured selector, semantic markup, or common product-price attributes."""
    if selector:
        selected = _select_one(root, selector)
        if isinstance(selected, _AttributeTag):
            value = normalize_text(selected.element.get(selected.attribute), 120)
        elif selected is not None:
            value = _price_node_text(selected, root)
        else:
            value = ""
        if _valid_price_text(value):
            return value
    if not fallback:
        return ""
    for candidate_selector in _PRICE_SELECTORS:
        try:
            nodes = root.select(candidate_selector, limit=60)
        except SelectorSyntaxError:
            continue
        for node in nodes:
            value = _price_node_text(node, root)
            if value:
                return value
    return ""


def _structured_entries(soup: BeautifulSoup) -> list[tuple[str, dict]]:
    entries: list[tuple[str, dict]] = []

    def walk(node):
        if isinstance(node, dict):
            kinds = node.get("@type", [])
            kinds = [kinds] if isinstance(kinds, str) else kinds
            kind = next((value for value in kinds if value in {
                "Product", "ProductGroup", "JobPosting", "Article", "NewsArticle",
                "BlogPosting", "WebPage", "Event", "Course", "Book", "Service",
            }), None)
            if kind:
                entries.append((kind, node))
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    for script in soup.select('script[type="application/ld+json"]')[:30]:
        try:
            walk(json.loads(script.string or script.get_text()))
        except (json.JSONDecodeError, TypeError):
            continue
    return entries


def _schema_value(value: object, keys: tuple[str, ...] = ("name", "url", "contentUrl")) -> str:
    if isinstance(value, dict):
        return normalize_text(next((value.get(key) for key in keys if value.get(key)), ""), 2000)
    if isinstance(value, list):
        return _schema_value(value[0], keys) if value else ""
    return normalize_text(value, 2000)


def _first_present(*values: object) -> object | None:
    return next((value for value in values if value is not None and value != ""), None)


def _schema_record(kind: str, schema: dict, final_url: str, config: dict) -> NormalizedRecord | None:
    name = normalize_text(schema.get("name") or schema.get("headline") or schema.get("title"), 240)
    if not name:
        return None
    offer = schema.get("offers", {}) if kind in {"Product", "ProductGroup"} else {}
    if isinstance(offer, list):
        offer = offer[0] if offer else {}
    if not isinstance(offer, dict):
        offer = {}
    brand = schema.get("brand") or schema.get("hiringOrganization") or schema.get("author") or schema.get("publisher") or schema.get("organizer") or {}
    if isinstance(brand, list):
        brand = brand[0] if brand else {}
    price_specification = offer.get("priceSpecification", {})
    if isinstance(price_specification, list):
        price_specification = price_specification[0] if price_specification else {}
    if not isinstance(price_specification, dict):
        price_specification = {}
    raw_price = _first_present(
        offer.get("price"),
        offer.get("lowPrice"),
        price_specification.get("price"),
        price_specification.get("minPrice"),
        schema.get("price"),
    )
    raw_currency = offer.get("priceCurrency") or schema.get("priceCurrency")
    if kind == "JobPosting":
        raw_price = None
        raw_currency = None
    return NormalizedRecord(
        product_name=name,
        price=normalize_price(raw_price),
        currency=normalize_currency(raw_currency, raw_price),
        availability=normalize_availability(offer.get("availability") or schema.get("availability")),
        url=urljoin(final_url, _schema_value(schema.get("url")) or final_url),
        description=normalize_text(schema.get("description") or schema.get("articleBody"), 5000),
        brand=_schema_value(brand, ("name", "legalName")) if isinstance(brand, (dict, list)) else normalize_text(brand, 120),
        category=normalize_text(schema.get("category") or config.get("default_category") or kind, 120),
        image_url=urljoin(final_url, _schema_value(schema.get("image"))) if schema.get("image") else None,
        source_date=normalize_source_date(
            schema.get("datePosted") or schema.get("datePublished") or schema.get("dateCreated")
            or schema.get("dateModified") or schema.get("releaseDate") or schema.get("dateAdded")
        ),
    )


def _first_link(item: Tag, preferred_text: str = "") -> str:
    links = item.select("a[href]")
    if not links:
        return ""
    preferred = normalize_text(preferred_text, 500).casefold()

    def score(link: Tag) -> int:
        label = normalize_text(link.get_text(" ", strip=True), 1600).casefold()
        metadata = " ".join(str(value) for value in (link.get("class", []), link.get("rel", []), link.get("title", ""), link.get("href", ""))).casefold()
        result = 0
        if preferred and label == preferred:
            result += 100
        elif preferred and preferred in label:
            result += 80
        elif preferred and label and label in preferred:
            result += 30
        if re.search(r"product|item|permalink|detail|loopproduct", metadata):
            result += 24
        if re.search(r"category|breadcrumb|taxonomy|tag|brand", metadata):
            result -= 60
        if len(label) < 3:
            result -= 10
        return result

    return str(max(links, key=score).get("href") or "")


def parse_html_document(content: bytes, final_url: str, configuration: dict | None = None) -> list[NormalizedRecord]:
    config = configuration or {}
    selectors = config.get("selectors") or {}
    if not isinstance(selectors, dict):
        raise CollectionError("HTML selectors must be a JSON object", "invalid_selector")
    soup = BeautifulSoup(content, "html.parser")
    structured = _structured_entries(soup)
    item_selector = str(selectors.get("item") or "").strip()

    if item_selector:
        try:
            items = soup.select(item_selector)[:2000]
        except SelectorSyntaxError as exc:
            raise CollectionError("The item CSS selector is invalid", "invalid_selector") from exc
        if not items:
            raise CollectionError("The configured item selector matched no page elements", "selector_no_matches")
        records: list[NormalizedRecord] = []
        for item in items:
            name_selector = str(selectors.get("name") or "")
            name = _selector_text_for_item(soup, item, name_selector, 240)
            if not name and not name_selector:
                for candidate in item.select("h1, h2, h3, h4, h5, a[href]"):
                    name = normalize_text(candidate.get_text(" ", strip=True), 240)
                    if name:
                        break
            if not name:
                continue
            raw_url = _selector_text_for_item(soup, item, str(selectors.get("url") or ""), 2000)
            if not raw_url:
                raw_url = _first_link(item, name)
            description_selector = str(selectors.get("description") or "")
            description = _selector_text_for_item(soup, item, description_selector, 5000)
            if not description and not description_selector:
                description = normalize_text(item.get_text(" ", strip=True), 5000)
                if description.startswith(name):
                    description = description[len(name):].strip(" ·|—–-")
            raw_price = _price_for_item(soup, item, str(selectors.get("price") or ""))
            raw_currency = _selector_text_for_item(soup, item, str(selectors.get("currency") or ""), 12)
            raw_image = _selector_text_for_item(soup, item, str(selectors.get("image_url") or ""), 2000)
            records.append(NormalizedRecord(
                product_name=name,
                price=normalize_price(raw_price),
                currency=normalize_currency(raw_currency, raw_price),
                availability=normalize_availability(_selector_text_for_item(soup, item, str(selectors.get("availability") or ""), 120)),
                url=urljoin(final_url, raw_url) if raw_url else final_url,
                description=description,
                brand=_selector_text_for_item(soup, item, str(selectors.get("brand") or ""), 120),
                category=_selector_text_for_item(soup, item, str(selectors.get("category") or ""), 120) or normalize_text(config.get("default_category"), 120),
                image_url=urljoin(final_url, raw_image) if raw_image else None,
                source_date=normalize_source_date(_selector_text_for_item(soup, item, str(selectors.get("date") or ""), 180)),
            ))
        if not records:
            raise CollectionError("The item selector matched elements, but none contained a readable title", "selector_fields_missing")
        return sort_by_source_date(records)

    schema_records: list[NormalizedRecord] = []
    for kind, schema in structured:
        record = _schema_record(kind, schema, final_url, config)
        if record:
            schema_records.append(record)
    if len(schema_records) > 1 and not any(selectors.get(key) for key in ("name", "price", "currency", "availability", "url", "description", "brand", "category")):
        unique: dict[tuple[str, str], NormalizedRecord] = {}
        for record in schema_records:
            unique[(record.product_name.casefold(), str(record.url))] = record
        if len(unique) > 1:
            return sort_by_source_date(list(unique.values())[:2000])

    schema_kind, schema = structured[0] if structured else ("", {})
    base_record = _schema_record(schema_kind, schema, final_url, config) if schema_kind else None
    offer = schema.get("offers", {}) if schema_kind in {"Product", "ProductGroup"} else {}
    if isinstance(offer, list):
        offer = offer[0] if offer else {}
    if not isinstance(offer, dict):
        offer = {}
    name = _selector_text(soup, str(selectors.get("name") or ""), 240) or (base_record.product_name if base_record else "")
    if not name:
        if selectors.get("name"):
            raise CollectionError("The configured name selector did not find text on the page", "selector_fields_missing")
        title = soup.select_one('meta[property="og:title"]')
        name = normalize_text(title.get("content") if title else (soup.title.string if soup.title else ""), 240)
    if not name:
        raise CollectionError("Could not find a readable page title. Add a CSS selector or choose a listing page.", "parse_error")

    selected_price = extract_price_text(soup, str(selectors.get("price") or ""), fallback=False)
    structured_price = _first_present(offer.get("price"), offer.get("lowPrice"), base_record.price if base_record else None)
    raw_price = selected_price or structured_price
    if raw_price is None and not selectors.get("price"):
        raw_price = extract_price_text(soup)
    raw_currency = _selector_text(soup, str(selectors.get("currency") or ""), 12) or offer.get("priceCurrency") or (base_record.currency if base_record else None)
    raw_url = _selector_text(soup, str(selectors.get("url") or ""), 2000) or (base_record.url if base_record else schema.get("url")) or final_url
    raw_image = _selector_text(soup, str(selectors.get("image_url") or ""), 2000) or (base_record.image_url if base_record else schema.get("image"))
    description = _selector_text(soup, str(selectors.get("description") or ""), 5000) or (base_record.description if base_record else "") or normalize_text(schema.get("description"), 5000)
    brand = _selector_text(soup, str(selectors.get("brand") or ""), 120) or (base_record.brand if base_record else "")
    category = _selector_text(soup, str(selectors.get("category") or ""), 120) or (base_record.category if base_record else normalize_text(config.get("default_category"), 120))
    return [NormalizedRecord(
        product_name=name,
        price=normalize_price(raw_price),
        currency=normalize_currency(raw_currency, raw_price),
        availability=normalize_availability(_selector_text(soup, str(selectors.get("availability") or ""), 120) or (base_record.availability if base_record else "") or schema.get("availability")),
        url=urljoin(final_url, str(raw_url)),
        description=description,
        brand=_selector_text(soup, str(selectors.get("brand") or ""), 120) or normalize_text(brand, 120),
        category=category,
        image_url=urljoin(final_url, str(raw_image)) if isinstance(raw_image, str) and raw_image else None,
        source_date=normalize_source_date(
            _selector_text(soup, str(selectors.get("date") or ""), 180)
            or (base_record.source_date.isoformat() if base_record and base_record.source_date else None)
        ),
    )]


async def fetch_html(url: str, configuration: dict | None = None) -> SafeFetch:
    config = configuration or {}
    timeout = float(config.get("timeout", 20))
    headers = config.get("headers") if isinstance(config.get("headers"), dict) else {}
    if config.get("render_js", False):
        from app.collectors.playwright_utils import render_public_page

        return await render_public_page(url, headers=headers, timeout=timeout)
    return await fetch_public(url, headers=headers, timeout=timeout)


class HTMLCollector(BaseCollector):
    async def collect(self, source: MonitoringSource) -> CollectorResult:
        config = source.configuration or {}
        plan = pagination_plan(config)
        max_pages = plan.max_pages if plan else 1
        collected_records: list[NormalizedRecord] = []
        seen_urls: set[str] = set()
        seen_page_signatures: set[tuple[str, ...]] = set()
        configuration_update = None
        omit_first_parameter_detected = False
        retries = 0
        status_code = None
        for page_index in range(max_pages):
            current_url = (
                first_page_url(
                    source.url,
                    plan.parameter,
                    config.get("query_params") if isinstance(config.get("query_params"), dict) else None,
                ) if plan and plan.omit_first_parameter and page_index == 0 else
                page_url(
                    source.url,
                    plan.parameter,
                    plan.start + page_index,
                    config.get("query_params") if isinstance(config.get("query_params"), dict) else None,
                ) if plan else source.url
            )
            if page_index:
                await asyncio.sleep(0.25)
            try:
                response = await fetch_html(current_url, config)
            except CollectionError as exc:
                if page_index == 0 and plan and plan.start == 1 and not plan.omit_first_parameter and exc.status_code in {404, 500}:
                    fallback_url = first_page_url(
                        source.url,
                        plan.parameter,
                        config.get("query_params") if isinstance(config.get("query_params"), dict) else None,
                    )
                    try:
                        response = await fetch_html(fallback_url, config)
                        omit_first_parameter_detected = True
                    except CollectionError:
                        raise
                elif page_index > 0 and exc.status_code in {404, 410}:
                    break
                else:
                    raise
            status_code = response.status_code
            retries += response.retries
            page_config = config
            if configuration_update and configuration_update.get("selectors"):
                page_config = {**config, "selectors": configuration_update["selectors"]}
            try:
                records, discovered_configuration = _parse_html_page(response, page_config, source.id)
            except CollectionError as exc:
                if page_index > 0 and exc.category in {"selector_no_matches", "selector_fields_missing", "selector_item_missing"}:
                    break
                raise
            if discovered_configuration and configuration_update is None:
                configuration_update = discovered_configuration
            if not records:
                if page_index == 0:
                    if omit_first_parameter_detected:
                        pagination_config = config.get("pagination") if isinstance(config.get("pagination"), dict) else {}
                        configuration_update = {**(configuration_update or {}), "pagination": {**pagination_config, "omit_first_parameter": True}}
                    return CollectorResult(records=[], http_status_code=status_code, retries=retries, configuration_update=configuration_update)
                break
            signature = tuple(sorted({str(record.url) for record in records}))
            if signature and signature in seen_page_signatures:
                break
            seen_page_signatures.add(signature)
            page_new_records = []
            for record in records:
                record_url = str(record.url)
                if record_url in seen_urls:
                    continue
                seen_urls.add(record_url)
                page_new_records.append(record)
            if page_index > 0 and not page_new_records:
                break
            collected_records.extend(page_new_records)

        if omit_first_parameter_detected:
            pagination_config = config.get("pagination") if isinstance(config.get("pagination"), dict) else {}
            configuration_update = {**(configuration_update or {}), "pagination": {**pagination_config, "omit_first_parameter": True}}

        return CollectorResult(
            records=sort_by_source_date(collected_records),
            http_status_code=status_code,
            retries=retries,
            configuration_update=configuration_update,
        )


def _parse_html_page(response: SafeFetch, config: dict, source_id: str) -> tuple[list[NormalizedRecord], dict | None]:
    content_type = response.content_type
    if content_type and "html" not in content_type and "xhtml" not in content_type:
        raise CollectionError("The configured HTML source did not return HTML", "invalid_content_type", response.status_code, response.retries)
    inspection = None
    try:
        selectors = config.get("selectors") if isinstance(config.get("selectors"), dict) else {}
        has_configured_selectors = any(str(value or "").strip() for value in selectors.values())
        if has_configured_selectors:
            if str(selectors.get("item") or "").strip():
                # A saved item selector defines the record boundary. Preserve
                # every configured selector and use it for each matching card.
                records = parse_html_document(response.content, response.final_url, config)
            else:
                # A user may configure only name/price selectors. Discover
                # repeated cards, then apply those exact selectors within them.
                from app.collectors.html_inspector import analyze_html_response

                inspection, records = analyze_html_response(response, config)
        else:
            from app.collectors.html_inspector import analyze_html_response

            inspection, records = analyze_html_response(response, config)
        if inspection and not inspection["selectors"].get("item") and inspection["field_report"].get("name", {}).get("matches", 0) > 1:
            raise CollectionError(
                "The name selector matched several page elements, but no product-card container could be identified. Add a selectors.item CSS selector.",
                "selector_item_missing",
                response.status_code,
                response.retries,
            )
    except CollectionError as exc:
        if exc.status_code is None:
            raise CollectionError(str(exc), exc.category, response.status_code, response.retries) from exc
        raise
    except Exception as exc:
        logger.exception("Unexpected HTML parser failure", extra={"source_id": source_id, "http_status_code": response.status_code})
        raise CollectionError(
            f"The page returned HTTP {response.status_code}, but the HTML parser failed ({type(exc).__name__})",
            "parser_internal_error",
            response.status_code,
            response.retries,
        ) from exc
    configuration_update = None
    if inspection and inspection["mode"] == "listing" and inspection["selectors"].get("item"):
        configuration_update = {
            "selectors": inspection["selectors"],
            "render_js": bool(config.get("render_js", False)),
            "timeout": float(config.get("timeout", 20)),
        }
    return records, configuration_update
