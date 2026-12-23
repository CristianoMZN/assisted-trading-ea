"""Pure ASGI middleware persisting raw HTTP request/response logs in SQLite.

The middleware never adds routes or alters request/response payloads, headers or
status codes. Authentication and cookie headers are omitted from stored header
maps as required by ``local-backend-storage``. Persistence is fail-open: a
logging failure never changes the HTTP response returned to the client.
"""

from __future__ import annotations

from collections.abc import Callable
import json
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete
from sqlalchemy.orm import Session

from backend.models import HttpRequestLog


logger = logging.getLogger("uvicorn.error")

# Headers omitted entirely from persisted header maps (never stored).
SENSITIVE_HEADERS = frozenset({
    "authorization",
    "proxy-authorization",
    "x-api-key",
    "api-key",
    "cookie",
    "set-cookie",
})

PRUNE_INTERVAL_SECONDS = 3600.0


def sanitize_headers(raw_headers: Any) -> dict[str, str]:
    """Convert ASGI header pairs to a lowercase dict without secret headers."""
    result: dict[str, str] = {}
    for key_raw, value_raw in raw_headers or []:
        key = (key_raw.decode("latin-1") if isinstance(key_raw, (bytes, bytearray)) else str(key_raw)).lower()
        value = value_raw.decode("latin-1") if isinstance(value_raw, (bytes, bytearray)) else str(value_raw)
        if key in SENSITIVE_HEADERS:
            continue
        result[key] = f"{result[key]}, {value}" if key in result else value
    return result


def _resolve_request_type(request_headers: dict[str, str], body_text: str) -> str | None:
    if body_text:
        try:
            parsed = json.loads(body_text)
        except (ValueError, TypeError):
            parsed = None
        if isinstance(parsed, dict) and isinstance(parsed.get("message_type"), str):
            return parsed["message_type"][:64]
    content_type = request_headers.get("content-type")
    if content_type:
        base = content_type.split(";", 1)[0].strip()
        return base[:64] if base else None
    return None


def save_http_request_log(
    session_factory: Callable[[], Session],
    record: dict[str, Any],
) -> None:
    """Insert one HTTP log row and commit."""
    with session_factory() as session:
        session.add(HttpRequestLog(**record))
        session.commit()


def prune_http_request_logs(
    session_factory: Callable[[], Session],
    retention_days: int,
    *,
    now: datetime | None = None,
) -> int:
    """Delete HTTP log rows older than ``retention_days``."""
    if not 1 <= retention_days <= 3650:
        raise ValueError("retention_days must be between 1 and 3650")
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=retention_days)
    with session_factory() as session:
        result = session.execute(delete(HttpRequestLog).where(HttpRequestLog.received_at < cutoff))
        deleted = int(result.rowcount or 0)
        session.commit()
        return deleted


class HttpRequestLogMiddleware:
    """Record HTTP exchanges without modifying traffic or adding routes."""

    def __init__(
        self,
        app: Any,
        *,
        session_factory_provider: Callable[[], Callable[[], Session]],
        enabled_provider: Callable[[], bool],
        retention_days_provider: Callable[[], int],
    ) -> None:
        self.app = app
        self.session_factory_provider = session_factory_provider
        self.enabled_provider = enabled_provider
        self.retention_days_provider = retention_days_provider
        self._last_prune_monotonic = 0.0

    async def __call__(self, scope: dict, receive: Callable, send: Callable) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        try:
            enabled = bool(self.enabled_provider())
        except Exception as exc:
            logger.warning("HTTP request log disabled by invalid configuration: %s", exc)
            enabled = False

        if not enabled:
            await self.app(scope, receive, send)
            return

        received_at = datetime.now(timezone.utc)
        start_monotonic = time.monotonic()

        request_chunks: list[bytes] = []
        request_messages: list[dict] = []
        while True:
            message = await receive()
            if message.get("type") == "http.disconnect":
                request_messages.append(message)
                break
            if message.get("type") != "http.request":
                continue
            request_chunks.append(message.get("body", b""))
            request_messages.append(message)
            if not message.get("more_body", False):
                break

        replay_index = 0

        async def replay_receive() -> dict:
            nonlocal replay_index
            if replay_index < len(request_messages):
                current = request_messages[replay_index]
                replay_index += 1
                return current
            return await receive()

        response_status: int | None = None
        response_headers: dict[str, str] = {}
        response_chunks: list[bytes] = []

        async def capture_send(message: dict) -> None:
            nonlocal response_status, response_headers
            if message.get("type") == "http.response.start":
                response_status = int(message.get("status", 200))
                response_headers = sanitize_headers(message.get("headers"))
            elif message.get("type") == "http.response.body":
                response_chunks.append(message.get("body", b""))
            await send(message)

        request_headers = sanitize_headers(scope.get("headers"))
        request_body_text = b"".join(request_chunks).decode("utf-8", errors="replace")

        try:
            await self.app(scope, replay_receive, capture_send)
        except Exception as exc:
            await self._record(
                scope=scope,
                method=scope.get("method", ""),
                request_headers=request_headers,
                request_body_text=request_body_text,
                response_status=response_status if response_status is not None else 500,
                response_headers=response_headers,
                response_body_text=(
                    f"{b''.join(response_chunks).decode('utf-8', errors='replace')}\n"
                    if response_chunks
                    else ""
                ) + f"[unhandled_exception] {type(exc).__name__}: {exc}",
                received_at=received_at,
                start_monotonic=start_monotonic,
            )
            raise

        await self._record(
            scope=scope,
            method=scope.get("method", ""),
            request_headers=request_headers,
            request_body_text=request_body_text,
            response_status=response_status if response_status is not None else 500,
            response_headers=response_headers,
            response_body_text=b"".join(response_chunks).decode("utf-8", errors="replace"),
            received_at=received_at,
            start_monotonic=start_monotonic,
        )

    async def _record(
        self,
        *,
        scope: dict,
        method: str,
        request_headers: dict[str, str],
        request_body_text: str,
        response_status: int,
        response_headers: dict[str, str],
        response_body_text: str,
        received_at: datetime,
        start_monotonic: float,
    ) -> None:
        completed_at = datetime.now(timezone.utc)
        duration_ms = max(0, int(round((time.monotonic() - start_monotonic) * 1000)))
        record = {
            "received_at": received_at,
            "endpoint": str(scope.get("path") or "")[:255],
            "method": str(method or "")[:16],
            "request_type": _resolve_request_type(request_headers, request_body_text),
            "request_headers": request_headers,
            "request_body": request_body_text,
            "response_status": int(response_status),
            "response_headers": response_headers,
            "response_body": response_body_text,
            "completed_at": completed_at,
            "duration_ms": duration_ms,
        }
        # Run synchronously on the caller thread, matching AnalysisRepository:
        # this preserves thread-local SQLite connections (including sqlite://
        # in-memory databases used by tests) and avoids blocking on pool setup.
        try:
            session_factory = self.session_factory_provider()
            save_http_request_log(session_factory, record)
        except Exception as exc:
            logger.warning("HTTP request log persistence failed (request unaffected): %s", exc)
            return

        now_monotonic = time.monotonic()
        if now_monotonic - self._last_prune_monotonic < PRUNE_INTERVAL_SECONDS:
            return
        self._last_prune_monotonic = now_monotonic
        try:
            retention_days = self.retention_days_provider()
            prune_http_request_logs(
                self.session_factory_provider(),
                retention_days,
            )
        except Exception as exc:
            logger.warning("HTTP request log retention prune failed (request unaffected): %s", exc)
