from __future__ import annotations

import logging
import re
from statistics import median

from bs4 import BeautifulSoup, Tag

from app.collectors.base import CollectionError, NormalizedRecord
from app.collectors.html import fetch_html, parse_html_document
from app.collectors.normalize import normalize_price, normalize_source_date, normalize_text, sort_by_source_date

_TOKEN = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")
_LIST_WORDS = re.compile(r"job|vacan|listing|result|product|item|offer|card|career|position", re.I)
logger = logging.getLogger(__name__)


def _element_selector(node: Tag, class_limit: int = 2) -> str:
    tag = node.name or "div"
    node_id = node.get("id")
    if isinstance(node_id, str) and _TOKEN.fullmatch(node_id):
        base = f"{tag}#{node_id}"
        classes = [value for value in node.get("class", []) if isinstance(value, str) and _TOKEN.fullmatch(value)]
        return base + "".join(f'[class~="{value}"]' for value in classes[:class_limit])
    classes = [value for value in node.get("class", []) if isinstance(value, str) and _TOKEN.fullmatch(value)]
    if classes:
        return tag + "".join(f'[class~="{value}"]' for value in classes[:class_limit])
    return tag


def _class_tokens(node: Tag) -> set[str]:
    return {value for value in node.get("class", []) if isinstance(value, str) and _TOKEN.fullmatch(value)}


def _segment_selector(node: Tag, classes: set[str] | None = None, node_id: str | None = None) -> str:
    tag = node.name or "div"
    identity = node_id if node_id and _TOKEN.fullmatch(node_id) else None
    selected_classes = _class_tokens(node) if classes is None else classes
    base = f"{tag}#{identity}" if identity else tag
    return base + "".join(f'[class~="{value}"]' for value in sorted(selected_classes))


def _shared_root(nodes: list[Tag]) -> Tag | None:
    if not nodes:
        return None
    common = [ancestor for ancestor in nodes[0].parents if isinstance(ancestor, Tag) and all(any(ancestor is parent for parent in node.parents) for node in nodes[1:])]
    return next((ancestor for ancestor in common if isinstance(ancestor.get("id"), str) and _TOKEN.fullmatch(ancestor.get("id", ""))), common[0] if common else None)


def _path_from_root(node: Tag, root: Tag) -> list[Tag] | None:
    path: list[Tag] = []
    current: Tag | None = node
    while current is not None and current is not root:
        path.append(current)
        current = current.parent if isinstance(current.parent, Tag) else None
    return list(reversed(path)) if current is root else None


def _full_path_selector(nodes: list[Tag], soup: BeautifulSoup) -> str:
    """Build a stable, fully scoped path using classes shared across all records."""
    if not nodes:
        return ""
    root = _shared_root(nodes)
    if root is None:
        return _element_selector(nodes[0], 8)
    paths = [_path_from_root(node, root) for node in nodes]
    if any(path is None for path in paths):
        return _element_selector(nodes[0], 8)
    valid_paths = [path for path in paths if path is not None]
    if not valid_paths or len({len(path) for path in valid_paths}) != 1:
        return _element_selector(nodes[0], 8)
    segments: list[str] = []
    for depth, column in enumerate(zip(*valid_paths)):
        tags = {node.name for node in column}
        if len(tags) != 1:
            return _element_selector(nodes[0], 8)
        shared_classes = set.intersection(*(_class_tokens(node) for node in column))
        ids = {str(node.get("id") or "") for node in column}
        shared_id = next(iter(ids)) if len(ids) == 1 else None
        segments.append(_segment_selector(column[0], shared_classes, shared_id))
    selector = _segment_selector(root) + (" > " + " > ".join(segments) if segments else "")
    try:
        actual = soup.select(selector, limit=2000)
    except Exception:
        return _element_selector(nodes[0], 8)
    if len(actual) != len(nodes) or {id(node) for node in actual} != {id(node) for node in nodes}:
        return _element_selector(nodes[0], 8)
    return selector


def _globalize_field_selector(items: list[Tag], soup: BeautifulSoup, selector: str, attribute: str | None = None, minimum_coverage: float = 0.6) -> str:
    if not selector:
        return ""
    css = selector.split("::attr(", 1)[0]
    matched: list[Tag] = []
    for item in items:
        try:
            node = item.select_one(css)
        except Exception:
            return selector + (f"::attr({attribute})" if attribute else "")
        if node is not None:
            matched.append(node)
    if len(matched) / max(1, len(items)) < minimum_coverage:
        return selector + (f"::attr({attribute})" if attribute else "")
    full = _full_path_selector(matched, soup)
    return (full or selector) + (f"::attr({attribute})" if attribute else "")


def _selector_match_count(soup: BeautifulSoup, selector: str) -> int:
    if not selector:
        return 0
    css = selector.split("::attr(", 1)[0]
    try:
        return len(soup.select(css, limit=2000))
    except Exception:
        return 0


def _candidate_selector(node: Tag, classes: list[str] | None = None) -> str:
    node_id = node.get("id")
    if isinstance(node_id, str) and _TOKEN.fullmatch(node_id):
        return f"#{node_id}"
    tokens = classes if classes is not None else [value for value in node.get("class", []) if isinstance(value, str) and _TOKEN.fullmatch(value)][:2]
    base = (node.name or "div") + "".join(f'[class~="{value}"]' for value in tokens)
    parent = node.parent
    while isinstance(parent, Tag):
        parent_id = parent.get("id")
        if isinstance(parent_id, str) and _TOKEN.fullmatch(parent_id):
            return f"#{parent_id} {base}"
        parent = parent.parent
    return base


def _text(node: Tag | None, limit: int = 500) -> str:
    return normalize_text(node.get_text(" ", strip=True), limit) if node else ""


def _selector_value(root: Tag, selector: str, limit: int = 500, min_length: int = 1, *, price: bool = False) -> str:
    if not selector:
        return ""
    attribute = None
    if "::attr(" in selector and selector.endswith(")"):
        selector, attribute = selector.rsplit("::attr(", 1)
        attribute = attribute[:-1].strip()
    try:
        nodes = root.select(selector, limit=30)
    except Exception:
        return ""
    for node in nodes:
        if price:
            ancestor: Tag | None = node
            old_price = False
            while isinstance(ancestor, Tag):
                metadata = " ".join(str(value) for value in (ancestor.get("class", []), ancestor.get("id", "")))
                if ancestor.name in {"del", "s"} or re.search(r"(^|[-_\s])(old|was|previous|original|compare|strike)([-_\s]|$)", metadata, re.I):
                    old_price = True
                    break
                if ancestor is root:
                    break
                ancestor = ancestor.parent if isinstance(ancestor.parent, Tag) else None
            if old_price:
                continue
        if attribute:
            value = node.get(attribute)
        elif node.name == "meta":
            value = node.get("content")
        elif node.name == "time":
            value = node.get("datetime") or node.get_text(" ", strip=True)
        elif node.name in {"img", "source"}:
            value = next((node.get(key) for key in ("data-src", "data-original", "src", "alt") if node.get(key)), "")
        elif price:
            value = next((node.get(key) for key in ("data-current-price", "data-sale-price", "data-product-price", "data-price", "data-price-amount", "data-amount", "content", "value", "aria-label") if node.get(key)), node.get_text(" ", strip=True))
        else:
            value = next((node.get(key) for key in ("datetime", "content", "data-date", "data-time", "data-timestamp") if node.get(key)), node.get_text(" ", strip=True))
        normalized = normalize_text(value, limit)
        if len(normalized) >= min_length and (not price or normalize_price(normalized) is not None):
            return normalized
    return ""


def _item_fingerprint(node: Tag) -> str:
    return _text(node, 1600).casefold()


def _visible_items(nodes: list[Tag]) -> list[Tag]:
    result = []
    for node in nodes:
        if node.find_parent(["nav", "header", "footer"]):
            continue
        text = _text(node, 1600)
        meaningful_links = [link for link in node.select("a[href]") if len(_text(link, 240)) >= 3]
        if 12 <= len(text) <= 1400 and 1 <= len(meaningful_links) <= 6:
            result.append(node)
    return result


def _item_candidate(soup: BeautifulSoup) -> tuple[str | None, list[Tag], float]:
    selectors: set[str] = set()
    for node in soup.find_all(["article", "li", "tr", "table", "div", "section"], limit=1800):
        classes = [value for value in node.get("class", []) if isinstance(value, str) and _TOKEN.fullmatch(value)]
        if classes:
            selectors.add(_candidate_selector(node))
            selectors.update(_candidate_selector(node, [value]) for value in classes[:8])
        elif node.name in {"article", "li", "tr", "table"}:
            selectors.add(_candidate_selector(node, []))

    best: tuple[str | None, list[Tag], float] = (None, [], 0.0)
    for selector in selectors:
        try:
            nodes = soup.select(selector, limit=150)
        except Exception:
            continue
        items = _visible_items(nodes)
        if len(items) < 2 or len(items) > 100:
            continue
        fingerprints = [_item_fingerprint(item) for item in items]
        unique_ratio = len(set(fingerprints)) / max(1, len(fingerprints))
        if unique_ratio < 0.4:
            continue
        ratio = len(items) / max(1, len(nodes))
        if ratio < 0.55:
            continue
        keyword = 4.0 if _LIST_WORDS.search(selector) else 0.0
        lengths = [len(_text(item, 1600)) for item in items]
        consistency = 1.0 - min(1.0, (median(lengths) - min(lengths)) / max(200, median(lengths)))
        score = min(len(items), 24) * 0.3 + ratio * 7 + keyword + max(0.0, consistency) * 1.5 + unique_ratio * 4
        # Prefer the specific repeated container when a generic tag also matches it.
        score += min(3.0, selector.count("[class~=") * 0.8 + selector.count("#") * 1.5)
        if score > best[2]:
            best = (selector, items, score)
    return best


def _infer_items_from_fields(soup: BeautifulSoup, selectors: dict) -> tuple[str | None, list[Tag], float]:
    """Infer repeated product cards from explicitly configured name/price selectors."""
    name_selector = str(selectors.get("name") or "").strip()
    if not name_selector:
        return None, [], 0.0
    name_css = name_selector.split("::attr(", 1)[0]
    price_selector = str(selectors.get("price") or "").strip()
    price_css = price_selector.split("::attr(", 1)[0]
    try:
        name_nodes = soup.select(name_css, limit=2000)
        price_nodes = soup.select(price_css, limit=2000) if price_css else []
    except Exception:
        return None, [], 0.0
    if len(name_nodes) < 2:
        return None, [], 0.0

    best: tuple[list[Tag], float] = ([], 0.0)
    for depth in range(1, 10):
        containers: list[Tag] = []
        for name_node in name_nodes:
            current: Tag | None = name_node
            for _ in range(depth):
                current = current.parent if isinstance(current, Tag) and isinstance(current.parent, Tag) else None
            if current is not None and current.name not in {"body", "html", "main"}:
                containers.append(current)
        if len(containers) != len(name_nodes) or len({id(node) for node in containers}) != len(containers):
            continue
        visible = _visible_items(containers)
        if len(visible) != len(containers):
            continue
        price_coverage = 1.0
        if price_nodes:
            price_coverage = sum(any(node is item or item in node.parents for node in price_nodes) for item in visible) / len(visible)
            if price_coverage < 0.65:
                continue
        class_text = " ".join(" ".join(str(value) for value in item.get("class", [])) for item in visible)
        semantic_bonus = 3.0 if re.search(r"product|item|card|listing|result|offer", class_text, re.I) else 0.0
        lengths = [len(_text(item, 2400)) for item in visible]
        median_length = median(lengths)
        size_score = max(0.0, 2.0 - median_length / 1000)
        score = 10 * price_coverage + semantic_bonus + size_score - depth * 0.08
        if score > best[1]:
            best = (visible, score)
    if not best[0]:
        return None, [], 0.0
    selector = _full_path_selector(best[0], soup)
    return selector, best[0], best[1]


def _child_selector(items: list[Tag], kind: str) -> str:
    static = {
        "name": ["h1", "h2", "h3", "h4", "h5", '[itemprop="title"]', '[itemprop="name"]', "a[href]", "a"],
        "brand": ['[itemprop="brand"]', '[itemprop="hiringOrganization"]', '[class*="company"]', '[class*="employer"]', '[class*="brand"]', "small"],
        "price": [
            'meta[itemprop="price"]', 'meta[property="product:price:amount"]',
            'meta[property="og:price:amount"]', '[itemprop="price"]',
            '[data-current-price]', '[data-sale-price]', '[data-product-price]', '[data-price]',
            '[class*="current-price" i]', '[class*="sale-price" i]', '[class*="final-price" i]',
            '[class*="special-price" i]', '[class*="product-price" i]', '.price ins',
            '[class*="price" i]', '[class*="cost" i]', '[class*="amount" i]',
        ],
        "availability": ['[itemprop="availability"]', '[class*="availability"]', '[class*="stock"]'],
        "date": ["time[datetime]", "time", 'meta[property="article:published_time"]', 'meta[name="date"]', 'meta[name="pubdate"]', '[itemprop="datePublished"]', '[itemprop="datePosted"]', '[itemprop="dateCreated"]', '[itemprop="dateModified"]', '[class*="published"]', '[class*="posted"]', '[class*="date"]'],
    }[kind]
    candidates = set(static)
    semantic = {
        "name": re.compile(r"title|name|job|vacan|position|product", re.I),
        "brand": re.compile(r"company|employer|brand|organization", re.I),
        "price": re.compile(r"price|cost|amount", re.I),
        "availability": re.compile(r"stock|availability|inventory", re.I),
        "date": re.compile(r"date|published|posted|created|timestamp|datetime|updated", re.I),
    }[kind]
    for item in items[:12]:
        for node in item.find_all(True, limit=160):
            classes = node.get("class", [])
            if any(semantic.search(str(value)) for value in classes):
                candidates.add(_element_selector(node, 8))
            elif kind == "name" and classes and _selector_value(item, _element_selector(node, 8), 1000, min_length=3):
                candidates.add(_element_selector(node, 8))

    best_selector = ""
    best_score = 0.0
    for selector in candidates:
        values: list[str] = []
        for item in items:
            try:
                value = _selector_value(item, selector, 1000, min_length=3 if kind == "name" else 1, price=kind == "price")
            except Exception:
                value = ""
            values.append(value)
        matches = [value for value in values if value]
        coverage = len(matches) / max(1, len(items))
        required_coverage = 0.82 if kind == "name" else 0.65
        if coverage < required_coverage:
            continue
        avg_length = sum(min(len(value), 240) for value in matches) / len(matches)
        if kind == "name":
            preference = 3.5 if re.match(r"h[1-5](?:$|[.#\[])", selector) else 0.0
            preference += 5.0 if re.search(r"product[-_ ]?title|product[-_ ]?name|title[-_ ]?product", selector, re.I) else 0.0
            preference += 2.4 if re.search(r"title|name|job|vacan|position|product", selector, re.I) else 0.0
            preference += 1.5 if selector.startswith("a") else 0.0
            preference += min(2.4, selector.count('[class~=') * 1.2 + selector.count("#") * 1.5)
            length_penalty = min(5.0, max(0.0, avg_length - 85) / 24)
            price_field_penalty = 12.0 if re.search(r"price|cost|amount|currency|review|rating", selector, re.I) else 0.0
            price_value_ratio = sum(bool(re.fullmatch(r"\s*(?:[$€£₾]\s*)?\d[\d,.]*\s*(?:USD|GEL|EUR)?\s*", value, re.I)) for value in matches) / len(matches)
            price_value_penalty = 12.0 if price_value_ratio >= 0.6 else 0.0
            noise_ratio = sum(bool(re.search(r"\b(?:read more|view details|add to cart|quick view|see more|details)\b|\b(?:კალათაში დამატება|სრულად ნახვა|დეტალები)\b", value, re.I)) for value in matches) / len(matches)
            uniqueness = len({value.casefold() for value in matches}) / len(matches)
            score = coverage * 8 + preference + min(avg_length, 50) / 100 + uniqueness * 2 - length_penalty - price_field_penalty - price_value_penalty - noise_ratio * 12
        elif kind == "brand":
            if not re.search(r"company|employer|brand|organization|hiring", selector, re.I):
                continue
            score = coverage * 8 + 4 + min(avg_length, 80) / 100
        elif kind == "price":
            if not re.search(r"price|cost|amount|itemprop", selector, re.I):
                continue
            score = coverage * 8 + 4
        elif kind == "date":
            date_coverage = sum(normalize_source_date(value) is not None for value in matches) / len(items)
            if date_coverage < 0.45:
                continue
            preference = 4.0 if re.search(r"time|datePublished|datePosted|published|posted|datetime", selector, re.I) else 0.0
            score = date_coverage * 8 + preference + min(2.0, selector.count('[class~=') * 0.8 + selector.count("#") * 1.2)
        else:
            score = coverage * 8 + 3
        if score > best_score:
            best_selector, best_score = selector, score
    return best_selector


def _url_selector(items: list[Tag], name_selector: str) -> str:
    candidates: set[str] = set()
    for item in items[:24]:
        name = _selector_value(item, name_selector, 240, min_length=3)
        if not name:
            continue
        folded_name = name.casefold()
        for link in item.select("a[href]"):
            label = _text(link, 1600)
            title = normalize_text(link.get("title"), 500)
            if folded_name in label.casefold() or folded_name in title.casefold():
                classes = link.get("class", [])
                if classes or link.get("id"):
                    candidates.add(_element_selector(link, 2))

    best_selector = ""
    best_score = 0.0
    for selector in candidates:
        covered = 0
        relevant = 0
        for item in items:
            name = _selector_value(item, name_selector, 240, min_length=3)
            if not name:
                continue
            folded_name = name.casefold()
            try:
                links = item.select(selector)
            except Exception:
                continue
            link = next((node for node in links if node.get("href")), None)
            if link is None:
                continue
            covered += 1
            link_text = _text(link, 1600).casefold()
            link_title = normalize_text(link.get("title"), 500).casefold()
            if folded_name in link_text or folded_name in link_title:
                relevant += 1
        coverage = covered / max(1, len(items))
        relevance = relevant / max(1, covered)
        if coverage < 0.45 or relevance < 0.6:
            continue
        score = coverage * 8 + relevance * 8 + min(2.0, selector.count('[class~=') * 0.8 + selector.count("#") * 1.2)
        if score > best_score:
            best_selector, best_score = selector, score
    return best_selector


def analyze_html_response(response, configuration: dict | None = None) -> tuple[dict, list[NormalizedRecord]]:
    config = configuration or {}
    if response.content_type and "html" not in response.content_type and "xhtml" not in response.content_type:
        raise CollectionError("The configured source did not return an HTML page", "invalid_content_type", response.status_code, response.retries)

    soup = BeautifulSoup(response.content, "html.parser")
    page_text = normalize_text(soup.get_text(" ", strip=True), 5000).casefold()
    title_text = normalize_text(soup.title.get_text(" ", strip=True) if soup.title else "", 500).casefold()
    block_markers = ("access denied", "captcha", "verify you are human", "checking your browser", "unusual traffic", "enable javascript and cookies", "security check")
    if any(marker in title_text or (marker in page_text[:500] and len(page_text) < 1800) for marker in block_markers):
        raise CollectionError("The page returned an access check instead of its public content", "blocked_page", response.status_code, response.retries)
    supplied = config.get("selectors") if isinstance(config.get("selectors"), dict) else {}
    supplied = {str(key): str(value).strip() for key, value in supplied.items() if str(value or "").strip()}
    supplied_item = supplied.get("item", "")
    if supplied_item:
        try:
            items = soup.select(supplied_item, limit=2000)
        except Exception as exc:
            raise CollectionError("The configured item CSS selector is invalid", "invalid_selector", response.status_code, response.retries) from exc
        if not items:
            raise CollectionError("The configured item selector matched no page elements", "selector_no_matches", response.status_code, response.retries)
        item_selector, score = supplied_item, 24.0 if len(items) > 1 else 10.0
    else:
        item_selector, items, score = _infer_items_from_fields(soup, supplied)
        if not item_selector:
            item_selector, items, score = _item_candidate(soup)

    detected: dict[str, str] = {}
    if item_selector and items:
        detected_item = supplied_item or _full_path_selector(items, soup) or item_selector
        detected["item"] = detected_item
        auto_name = _child_selector(items, "name")
        if auto_name:
            detected["name"] = _globalize_field_selector(items, soup, auto_name)
            auto_url = _url_selector(items, auto_name)
            if auto_url:
                detected["url"] = _globalize_field_selector(items, soup, auto_url, "href")
        for key in ("brand", "price", "availability", "date"):
            candidate = _child_selector(items, key)
            if candidate:
                detected[key] = _globalize_field_selector(items, soup, candidate)

    selectors = {**detected, **supplied}
    item_selector = selectors.get("item", item_selector or "")
    name_matches = _selector_match_count(soup, selectors.get("name", ""))
    price_matches = _selector_match_count(soup, selectors.get("price", ""))
    warnings: list[str] = []
    mode = "listing" if item_selector else "single_page"
    if not item_selector:
        warnings.append("განმეორებადი პროდუქტის ბარათები ვერ ამოიცნო. დაამატე item სელექტორი ან შეამოწმე, გვერდზე რამდენიმე პროდუქტი ჩანს თუ არა.")
        if name_matches > 1:
            warnings.append(f"name სელექტორი {name_matches} ელემენტს ემთხვევა, მაგრამ საერთო პროდუქტის ბარათი ვერ დადგინდა. მიუთითე selectors.item, რომ სხვადასხვა პროდუქტის ველები ერთმანეთში არ აირიოს.")
    elif not selectors.get("name"):
        warnings.append("ბარათები იპოვა, მაგრამ სახელის ველი ვერ მოიძებნა. მიუთითე name სელექტორი.")
    if item_selector and not selectors.get("url"):
        warnings.append("პროდუქტის მისამართი ავტომატურად ვერ მოიძებნა; მისამართად გვერდის ბმული შეიძლება გამოყენდეს.")
    if item_selector and not selectors.get("date"):
        warnings.append("ჩანაწერებში თარიღის ველი ვერ მოიძებნა; რიგი გვერდზე გამოჩენის მიხედვით შენარჩუნდება.")

    final_config = {
        "selectors": selectors,
        "render_js": bool(config.get("render_js", False)),
        "timeout": float(config.get("timeout", 20)),
    }
    records = parse_html_document(response.content, response.final_url, final_config)
    item_count = len(items) if item_selector else 0
    name_count = sum(bool(record.product_name) for record in records)
    price_count = sum(record.price is not None for record in records)
    if not item_selector and len(records) > 1:
        mode = "listing"
        warnings.append("რამდენიმე ჩანაწერი გვერდის სტრუქტურირებული მონაცემებიდან ამოიღო.")
    if item_selector and item_count and name_count < item_count:
        warnings.append(f"სახელის სელექტორმა {name_count} სახელი იპოვა {item_count} ბარათიდან. გადაამოწმე name სელექტორის სრული გზა.")
    if item_selector and selectors.get("price") and price_count == 0:
        warnings.append("მითითებული price სელექტორი არც ერთ ბარათში ვერ მოიძებნა. გადაამოწმე CSS გზა და ფასი.")
    elif item_selector and item_count and 0 < price_count < item_count:
        warnings.append(f"ფასი მხოლოდ {price_count} ბარათში მოიძებნა {item_count}-დან.")
    elif item_selector and records and not selectors.get("price") and price_count == 0:
        warnings.append("ფასის ველი ვერ მოიძებნა; მიუთითე კონკრეტული price სელექტორი.")
    if len(records) >= 3:
        unique_names = len({record.product_name.casefold() for record in records})
        if unique_names / len(records) < 0.65:
            warnings.append("რამდენიმე ბარათზე ერთი და იგივე სახელი ამოიკითხა. გადაამოწმე name სელექტორი — შესაძლოა ის სათაურის ნაცვლად საერთო ტექსტს ირჩევდეს.")
    if item_selector and records and not selectors.get("availability"):
        warnings.append("მარაგის/ხელმისაწვდომობის ველი ავტომატურად ვერ მოიძებნა. თუ საიტი აჩვენებს, დაამატე „availability“ სელექტორი.")
    records = sort_by_source_date(records)
    confidence = "მაღალი" if item_selector and score >= 13 and selectors.get("name") and name_count == item_count and (price_count > 0 or not selectors.get("price")) else "საშუალო" if item_selector or records else "დაბალი"

    inspection = {
        "ok": True,
        "final_url": response.final_url,
        "http_status_code": response.status_code,
        "content_type": response.content_type,
        "mode": mode,
        "confidence": confidence,
        "records_found": len(records),
        "selectors": selectors,
        "field_report": {
            "item": {"selector": selectors.get("item", ""), "found": item_count},
            "name": {"selector": selectors.get("name", ""), "found": name_count, "matches": name_matches},
            "url": {"selector": selectors.get("url", ""), "found": sum(bool(record.url) for record in records)},
            "price": {"selector": selectors.get("price", ""), "found": price_count, "matches": price_matches},
            "availability": {"selector": selectors.get("availability", ""), "found": sum(record.availability != "unknown" for record in records)},
            "date": {"selector": selectors.get("date", ""), "found": sum(record.source_date is not None for record in records)},
        },
        "configuration": final_config,
        "warnings": warnings,
        "preview": [
            {
                "product_name": record.product_name,
                "price": record.price,
                "currency": record.currency,
                "availability": record.availability,
                "brand": record.brand,
                "category": record.category,
                "description": record.description[:280],
                "source_date": record.source_date.isoformat() if record.source_date else None,
            }
            for record in records[:5]
        ],
    }
    return inspection, records


async def inspect_html_url(url: str, configuration: dict | None = None) -> dict:
    response = await fetch_html(url, configuration)
    try:
        inspection, _records = analyze_html_response(response, configuration)
    except CollectionError as exc:
        if exc.status_code is None:
            raise CollectionError(str(exc), exc.category, response.status_code, response.retries) from exc
        raise
    except Exception as exc:
        logger.exception("Unexpected HTML inspection failure", extra={"http_status_code": response.status_code})
        raise CollectionError(
            f"The page returned HTTP {response.status_code}, but HTML inspection failed ({type(exc).__name__})",
            "parser_internal_error",
            response.status_code,
            response.retries,
        ) from exc
    return inspection
