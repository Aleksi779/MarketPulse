from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Callable, TypeVar

from pydantic import BaseModel, ValidationError

from app.core.config import settings

logger = logging.getLogger(__name__)
SchemaT = TypeVar("SchemaT", bound=BaseModel)
_usage: dict[str, int] = defaultdict(int)
_usage_lock = asyncio.Lock()
_HTTP_TIMEOUT_MS = 30_000
_ASYNC_TIMEOUT_SECONDS = 32


class AIUnavailable(RuntimeError):
    pass


class AIOutputError(RuntimeError):
    pass


def _status_code(exc: Exception) -> int | str | None:
    value = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if value is None:
        value = getattr(exc, "status", None)
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return str(value)


def _api_failure_message(exc: Exception, *, operation: str) -> str:
    code = _status_code(exc)
    status_name = str(getattr(exc, "status", "")).upper()
    code_text = str(code or "").upper()
    error_type = type(exc).__name__.lower()
    if "timeout" in error_type or "timedout" in error_type:
        return "Gemini request timed out"
    if code in {401, 403} or code_text in {"401", "403"} or status_name in {"UNAUTHENTICATED", "PERMISSION_DENIED"}:
        return "Gemini rejected the API key or the key does not have access to this API"
    if code == 404 or code_text == "404" or status_name == "NOT_FOUND":
        return "Gemini model was not found for this API key"
    if code == 429 or code_text == "429" or status_name == "RESOURCE_EXHAUSTED":
        return "Gemini API quota or request rate limit was reached"
    if isinstance(code, int) and code >= 500:
        return "Gemini API returned a server error"
    if code == 400 or code_text == "400" or status_name in {"INVALID_ARGUMENT", "FAILED_PRECONDITION"}:
        return "Gemini rejected the request format; check the configured model and output schema"
    return "Gemini could not analyze the supplied market data" if operation == "analysis" else "Gemini could not answer from the supplied workspace data"


def _log_gemini_failure(operation: str, exc: Exception, duration_ms: int) -> None:
    logger.warning(
        "Gemini generation request failed",
        extra={
            "operation": operation,
            "model": settings.gemini_model,
            "duration_ms": duration_ms,
            "error_category": type(exc).__name__,
            "upstream_status": _status_code(exc),
        },
    )


async def _run_gemini_request(operation: str, call: Callable[[], str]) -> str:
    started = time.monotonic()
    logger.info(
        "Gemini generation request started",
        extra={"operation": operation, "model": settings.gemini_model},
    )
    try:
        result = await asyncio.wait_for(asyncio.to_thread(call), timeout=_ASYNC_TIMEOUT_SECONDS)
    except asyncio.TimeoutError as exc:
        duration_ms = int((time.monotonic() - started) * 1000)
        _log_gemini_failure(operation, exc, duration_ms)
        raise AIUnavailable("Gemini request timed out") from exc
    except AIOutputError as exc:
        _log_gemini_failure(operation, exc, int((time.monotonic() - started) * 1000))
        raise
    except Exception as exc:
        duration_ms = int((time.monotonic() - started) * 1000)
        _log_gemini_failure(operation, exc, duration_ms)
        raise AIUnavailable(_api_failure_message(exc, operation=operation)) from exc
    logger.info(
        "Gemini generation request completed",
        extra={
            "operation": operation,
            "model": settings.gemini_model,
            "duration_ms": int((time.monotonic() - started) * 1000),
        },
    )
    return result


async def _reserve_request() -> None:
    day = datetime.now(timezone.utc).date().isoformat()
    async with _usage_lock:
        if _usage[day] >= settings.gemini_daily_request_limit:
            raise AIUnavailable("The configured daily Gemini request limit has been reached")
        _usage[day] += 1
        for old_day in tuple(_usage):
            if old_day != day:
                _usage.pop(old_day, None)


def _client():
    from google import genai
    from google.genai import types

    return genai.Client(
        api_key=settings.gemini_api_key,
        http_options=types.HttpOptions(
            timeout=_HTTP_TIMEOUT_MS,
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    )


def _call_generate_content(prompt: str, schema: type[SchemaT] | None = None) -> str:
    from google.genai import types

    client = _client()
    try:
        config_values: dict[str, object] = {"max_output_tokens": 4096}
        if schema is not None:
            config_values.update({
                "response_mime_type": "application/json",
                "response_schema": schema.model_json_schema(),
            })
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(**config_values),
        )
        text = getattr(response, "text", None)
        if not text or not text.strip():
            raise AIOutputError("Gemini returned an empty response")
        return text.strip()
    finally:
        client.close()


async def generate_structured(prompt: str, schema: type[SchemaT]) -> SchemaT:
    if not settings.gemini_api_key:
        raise AIUnavailable("Gemini is not configured")
    await _reserve_request()
    output = await _run_gemini_request("analysis", lambda: _call_generate_content(prompt, schema))
    try:
        return schema.model_validate_json(output)
    except ValidationError as exc:
        logger.warning(
            "Gemini structured response failed validation",
            extra={"operation": "analysis", "model": settings.gemini_model, "error_category": type(exc).__name__},
        )
        raise AIOutputError("Gemini response did not match the required schema") from exc


async def generate_text(prompt: str) -> str:
    if not settings.gemini_api_key:
        raise AIUnavailable("Gemini is not configured")
    await _reserve_request()
    return await _run_gemini_request("chat", lambda: _call_generate_content(prompt))


def json_for_prompt(value) -> str:
    return json.dumps(value, ensure_ascii=False, default=str, separators=(",", ":"))
