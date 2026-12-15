from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx

from app.collectors.base import CollectionError
from app.core.config import settings
from app.core.ssrf import UnsafeTarget, validate_public_url

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class SafeFetch:
    content: bytes
    status_code: int
    content_type: str
    retries: int
    final_url: str


async def fetch_public(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    params: dict[str, str] | None = None,
    timeout: float | None = None,
) -> SafeFetch:
    timeout = timeout or settings.default_collection_timeout
    request_headers = {"User-Agent": settings.request_user_agent, "Accept": "*/*"}
    request_headers.update({str(k): str(v) for k, v in (headers or {}).items()})
    current_url = url
    retries = 0

    for redirect_count in range(6):
        try:
            await validate_public_url(current_url)
        except UnsafeTarget as exc:
            raise CollectionError(str(exc), category="unsafe_target", retries=retries) from exc
        redirect_to: str | None = None
        for attempt in range(3):
            try:
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(timeout),
                    follow_redirects=False,
                    trust_env=False,
                ) as client:
                    async with client.stream("GET", current_url, headers=request_headers, params=params if redirect_count == 0 else None) as response:
                        status_code = response.status_code
                        if status_code in {301, 302, 303, 307, 308}:
                            location = response.headers.get("location")
                            if not location:
                                raise CollectionError("Source returned a redirect without a destination", "redirect_error", status_code, retries)
                            redirect_to = str(response.url.join(location))
                            break
                        if status_code == 429 or 500 <= status_code <= 599:
                            if attempt < 2:
                                retries += 1
                                await asyncio.sleep(0.4 * (2**attempt))
                                continue
                            raise CollectionError(f"Source returned HTTP {status_code}", "upstream_http_error", status_code, retries)
                        if status_code >= 400:
                            raise CollectionError(f"Source returned HTTP {status_code}", "upstream_http_error", status_code, retries)
                        content_length = response.headers.get("content-length")
                        if content_length and int(content_length) > settings.max_response_bytes:
                            raise CollectionError("Source response exceeds the configured size limit", "response_too_large", status_code, retries)
                        body = bytearray()
                        async for chunk in response.aiter_bytes():
                            body.extend(chunk)
                            if len(body) > settings.max_response_bytes:
                                raise CollectionError("Source response exceeds the configured size limit", "response_too_large", status_code, retries)
                        return SafeFetch(
                            content=bytes(body),
                            status_code=status_code,
                            content_type=response.headers.get("content-type", "").lower(),
                            retries=retries,
                            final_url=str(response.url),
                        )
            except CollectionError:
                raise
            except (httpx.TimeoutException, httpx.ConnectError, httpx.NetworkError) as exc:
                if attempt < 2:
                    retries += 1
                    await asyncio.sleep(0.4 * (2**attempt))
                    continue
                category = "timeout" if isinstance(exc, httpx.TimeoutException) else "network_error"
                raise CollectionError("Could not reach the configured source", category=category, retries=retries) from exc
            except ValueError as exc:
                raise CollectionError("Source returned an invalid response size", "invalid_response", retries=retries) from exc
        if redirect_to:
            old_host = urlparse(current_url).hostname
            new_host = urlparse(redirect_to).hostname
            if old_host and new_host and old_host.casefold() != new_host.casefold():
                request_headers = {key: value for key, value in request_headers.items() if key.casefold() not in {"authorization", "proxy-authorization", "cookie", "x-api-key", "api-key"}}
            current_url = redirect_to
            continue
        raise CollectionError("Source request could not be completed", "network_error", retries=retries)
    raise CollectionError("Source exceeded the redirect limit", "redirect_limit", retries=retries)

