"""Resolve the shared Telegram bot without exposing its token."""
import asyncio
import logging
import re
import time

import httpx

from app.core.config import settings

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

_lock = asyncio.Lock()
_cached_status = "unknown"
_expires_at = 0.0


def bot_url() -> str | None:
    username = settings.telegram_bot_username.lstrip("@")
    if not re.fullmatch(r"[A-Za-z0-9_]{5,32}", username):
        return None
    return f"https://t.me/{username}"


async def shared_bot_status() -> str:
    global _cached_status, _expires_at
    if time.monotonic() < _expires_at:
        return _cached_status
    async with _lock:
        if time.monotonic() < _expires_at:
            return _cached_status
        token = settings.telegram_bot_token
        status = "unconfigured"
        if token and bot_url():
            try:
                async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
                    response = await client.get(f"https://api.telegram.org/bot{token}/getMe")
                if response.status_code in {401, 404}:
                    status = "invalid"
                elif response.is_success:
                    data = response.json()
                    username = (data.get("result") or {}).get("username", "")
                    if data.get("ok") and username.casefold() == settings.telegram_bot_username.lstrip("@").casefold():
                        status = "ready"
                    else:
                        status = "mismatch"
                else:
                    status = "unavailable"
            except (httpx.HTTPError, ValueError, TypeError, AttributeError):
                status = "unavailable"
        _cached_status = status
        _expires_at = time.monotonic() + (300 if status == "ready" else 30)
        return status
