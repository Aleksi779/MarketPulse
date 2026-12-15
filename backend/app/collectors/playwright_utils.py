from __future__ import annotations

from urllib.parse import urlparse

from app.collectors.base import CollectionError
from app.collectors.http_utils import SafeFetch
from app.core.config import settings
from app.core.ssrf import UnsafeTarget, validate_public_url


async def render_public_page(url: str, *, headers: dict[str, str] | None = None, timeout: float = 20) -> SafeFetch:
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise CollectionError("JavaScript rendering requires the optional Playwright package and Chromium browser", "playwright_unavailable") from exc

    try:
        await validate_public_url(url)
    except UnsafeTarget as exc:
        raise CollectionError(str(exc), "unsafe_target") from exc

    custom_headers = {str(key): str(value) for key, value in (headers or {}).items()}
    origin_host = (urlparse(url).hostname or "").casefold()
    request_count = 0
    main_response = None
    try:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
            context = await browser.new_context(user_agent=settings.request_user_agent, accept_downloads=False, service_workers="block")

            async def guard(route):
                nonlocal request_count
                request = route.request
                parsed = urlparse(request.url)
                if parsed.scheme in {"data", "blob", "about"}:
                    await route.continue_()
                    return
                if parsed.scheme not in {"http", "https"}:
                    await route.abort()
                    return
                request_count += 1
                if request_count > 60 or request.resource_type in {"image", "font", "media"}:
                    await route.abort()
                    return
                try:
                    await validate_public_url(request.url)
                except UnsafeTarget:
                    await route.abort()
                    return
                safe_headers = dict(request.headers)
                # API credentials are sent only to the configured source origin.
                if (parsed.hostname or "").casefold() == origin_host:
                    safe_headers.update(custom_headers)
                else:
                    for key in list(safe_headers):
                        if key.casefold() in {"authorization", "proxy-authorization", "cookie", "x-api-key", "api-key"}:
                            safe_headers.pop(key, None)
                await route.continue_(headers=safe_headers)

            await context.route("**/*", guard)
            page = await context.new_page()
            main_response = await page.goto(url, wait_until="domcontentloaded", timeout=max(3000, int(timeout * 1000)))
            if main_response is None:
                raise CollectionError("JavaScript source returned no main document", "empty_response")
            if main_response.status >= 400:
                raise CollectionError(f"Source returned HTTP {main_response.status}", "upstream_http_error", main_response.status)
            try:
                await page.wait_for_load_state("networkidle", timeout=min(8000, max(1000, int(timeout * 500))))
            except Exception:
                pass
            content = (await page.content()).encode("utf-8")
            if len(content) > settings.max_response_bytes:
                raise CollectionError("Rendered source exceeds the configured size limit", "response_too_large", main_response.status)
            final_url = page.url
            await browser.close()
            return SafeFetch(content=content, status_code=main_response.status, content_type=main_response.headers.get("content-type", "text/html").lower(), retries=0, final_url=final_url)
    except CollectionError:
        raise
    except Exception as exc:
        raise CollectionError("JavaScript rendering failed", "render_error") from exc
