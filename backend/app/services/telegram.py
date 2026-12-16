"""Resolve the shared Telegram bot without exposing its token."""
import asyncio
import hashlib
import hmac
import logging
import re
import time
from urllib.parse import urlsplit

import httpx

from app.core.config import settings

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

_lock = asyncio.Lock()
_cached_status = "unknown"
_expires_at = 0.0


def bot_url() -> str | None:
    username = settings.telegram_bot_username.lstrip("@")
    if not re.fullmatch(r"[A-Za-z0-9_]{5,32}", username):
        return None
    return f"https://t.me/{username}"


def webhook_secret_token() -> str:
    """Return a stable Telegram webhook secret without exposing another setting."""
    configured = settings.telegram_webhook_secret.strip()
    if configured and re.fullmatch(r"[A-Za-z0-9_-]{1,256}", configured):
        return configured
    return hmac.new(
        settings.secret_key.encode("utf-8"),
        b"marketpulse-telegram-webhook-v1",
        hashlib.sha256,
    ).hexdigest()


def webhook_url() -> str | None:
    parsed = urlsplit(settings.frontend_url.strip().rstrip("/"))
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        return None
    return f"{parsed.scheme}://{parsed.netloc}/api/v1/telegram/webhook"


async def ensure_telegram_webhook() -> str:
    """Configure this bot's callback without taking over another app's webhook."""
    status = await shared_bot_status()
    if status != "ready":
        return status
    expected_url = webhook_url()
    if not expected_url:
        return "https_required"

    token = settings.telegram_bot_token
    api_root = f"https://api.telegram.org/bot{token}"
    try:
        async with httpx.AsyncClient(timeout=12, trust_env=False) as client:
            info_response = await client.get(f"{api_root}/getWebhookInfo")
            info_payload = info_response.json()
            if not info_response.is_success or not info_payload.get("ok"):
                return "unavailable"
            existing_url = str((info_payload.get("result") or {}).get("url") or "")
            if existing_url and existing_url.rstrip("/") != expected_url.rstrip("/"):
                return "conflict"
            set_response = await client.post(
                f"{api_root}/setWebhook",
                json={
                    "url": expected_url,
                    "secret_token": webhook_secret_token(),
                    "allowed_updates": ["message"],
                },
            )
            payload = set_response.json()
            return "ready" if set_response.is_success and payload.get("ok") else "unavailable"
    except (httpx.HTTPError, ValueError, TypeError, AttributeError) as exc:
        logger.warning("Telegram webhook setup failed (%s)", type(exc).__name__)
        return "unavailable"


def validate_webhook_secret(candidate: str | None) -> bool:
    return bool(candidate) and hmac.compare_digest(candidate, webhook_secret_token())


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
