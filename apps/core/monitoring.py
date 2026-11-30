"""
Error monitoring: Sentry and alerts to the admin's service Telegram chat.

- `init_sentry()` turns Sentry on when `SENTRY_DSN` is set, collecting no personal data.
- `send_ops_alert()` posts a message through the Telegram Bot API, with deduplication and an
  hourly limit, so a failure storm does not flood the chat. Without a bot token it does nothing.
- `TelegramAlertHandler` is a logging handler (level ERROR) that formats log records with their
  exception and request and sends them with `send_ops_alert()`.

Alerts never contain customer data: no request bodies, query strings, users or local variables.
"""

import hashlib
import html
import logging
import traceback
from typing import Any

import httpx
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from apps.core.version import get_project_version

# This module's own problems are logged below ERROR, so they never trigger an alert themselves.
logger = logging.getLogger(__name__)

TELEGRAM_API = "https://api.telegram.org"
TELEGRAM_TIMEOUT = 3
# The same problem is reported at most once per this period.
DEDUP_SECONDS = 10 * 60
# At most this many alerts per hour; the rest are dropped until the next hour.
HOURLY_LIMIT = 20
# Telegram allows 4096 characters per message.
MAX_MESSAGE = 4000
TRACEBACK_LINES = 12

LEVEL_ICONS = {"critical": "🔥", "error": "🔴", "warning": "🟠", "info": "🟢"}


def init_sentry(dsn: str, environment: str, traces_sample_rate: float) -> bool:
    """
    Start the Sentry SDK when a DSN is configured; return whether it is on.

    Called from `settings.py`, so it takes the values as arguments instead of reading settings.
    """
    if not dsn:
        return False
    import sentry_sdk

    sentry_sdk.init(
        dsn=dsn,
        environment=environment,
        release=f"shp-grape@{get_project_version()}",
        traces_sample_rate=traces_sample_rate,
        # Customer data stays out of Sentry: no users, cookies, bodies or local variables.
        data_collection={
            "user_info": False,
            "cookies": {"mode": "off"},
            "http_bodies": [],
            "url_query_params": {"mode": "off"},
            "stack_frame_variables": False,
        },
    )
    return True


def telegram_enabled() -> bool:
    return bool(settings.OPS_TELEGRAM_BOT_TOKEN and settings.OPS_TELEGRAM_CHAT_ID)


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()[:24]


def _within_hourly_limit() -> bool:
    key = f"ops:alerts:{timezone.now():%Y%m%d%H}"
    cache.add(key, 0, 60 * 60)
    try:
        count = cache.incr(key)
    except ValueError:  # the key expired between add() and incr()
        cache.set(key, 1, 60 * 60)
        count = 1
    return count <= HOURLY_LIMIT


def send_ops_alert(text: str, level: str = "error", dedup_key: str | None = None) -> bool:
    """
    Send `text` (Telegram HTML) to the service chat. Returns True when it was sent.

    Returns False without sending when Telegram is not configured, when the same `dedup_key`
    was sent within `DEDUP_SECONDS`, over the hourly limit, or when Telegram fails. It never
    raises: monitoring must not break the request that reported a problem.
    """
    if not telegram_enabled():
        return False
    if dedup_key and not cache.add(f"ops:dedup:{_digest(dedup_key)}", 1, DEDUP_SECONDS):
        return False
    if not _within_hourly_limit():
        return False

    icon = LEVEL_ICONS.get(level, "🔴")
    message = f"{icon} {text}"
    if len(message) > MAX_MESSAGE:
        message = message[: MAX_MESSAGE - 1] + "…"
    url = f"{TELEGRAM_API}/bot{settings.OPS_TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        response = httpx.post(
            url,
            json={
                "chat_id": settings.OPS_TELEGRAM_CHAT_ID,
                "text": message,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            timeout=TELEGRAM_TIMEOUT,
        )
        response.raise_for_status()
    except httpx.HTTPError as error:
        # The token is part of the URL: log only the error type and status.
        status = getattr(getattr(error, "response", None), "status_code", None)
        logger.warning("Telegram alert failed: %s %s", type(error).__name__, status or "")
        return False
    return True


def _short_traceback(exc_info: Any) -> str:
    lines = traceback.format_exception(*exc_info)
    text = "".join(lines).strip().splitlines()
    return "\n".join(text[-TRACEBACK_LINES:])


def _location(record: logging.LogRecord) -> str:
    """Where the problem happened: the innermost traceback frame, or the logging call."""
    if record.exc_info and record.exc_info[2]:
        frame = traceback.extract_tb(record.exc_info[2])[-1]
        return f"{frame.filename}:{frame.lineno}"
    return f"{record.pathname}:{record.lineno}"


def alert_dedup_key(record: logging.LogRecord) -> str:
    """Records of the same problem share a key: exception type (or message template) and place."""
    kind = record.exc_info[0].__name__ if record.exc_info and record.exc_info[0] else record.msg
    return f"{record.name}|{kind}|{_location(record)}"


def format_alert(record: logging.LogRecord) -> str:
    """A short Telegram HTML message about a log record, without customer data."""
    lines = [
        f"<b>{html.escape(settings.SENTRY_ENVIRONMENT)}</b> · v{get_project_version()} · "
        f"<code>{html.escape(record.name)}</code>",
        html.escape(record.getMessage()[:500]),
    ]
    request = getattr(record, "request", None)
    method, path = getattr(request, "method", None), getattr(request, "path", None)
    if method and path:
        # The path only: query strings may carry personal data.
        lines.append(f"<code>{html.escape(method)} {html.escape(path)}</code>")
    if record.exc_info and record.exc_info[0]:
        lines.append(f"<pre>{html.escape(_short_traceback(record.exc_info))}</pre>")
    event_id = getattr(record, "sentry_event_id", None)
    if event_id:
        lines.append(f"Sentry: <code>{html.escape(str(event_id))}</code>")
    return "\n".join(lines)


class TelegramAlertHandler(logging.Handler):
    """Send ERROR log records to the service Telegram chat (see `send_ops_alert`)."""

    def __init__(self, level: int = logging.ERROR) -> None:
        super().__init__(level)

    def emit(self, record: logging.LogRecord) -> None:
        if not telegram_enabled() or record.name.startswith(__name__):
            return
        try:
            level = "critical" if record.levelno >= logging.CRITICAL else "error"
            send_ops_alert(format_alert(record), level, dedup_key=alert_dedup_key(record))
        except Exception:
            self.handleError(record)


def _first(data: dict, *paths: str) -> str:
    """The first non-empty string found at dotted `paths` in nested dicts."""
    for path in paths:
        value: Any = data
        for part in path.split("."):
            value = value.get(part) if isinstance(value, dict) else None
        if isinstance(value, str) and value:
            return value
    return ""


def sentry_webhook_alert(payload: dict) -> tuple[str, str, str] | None:
    """
    Text, level and dedup key of a Sentry webhook (issue or alert rule), or None to ignore it.

    Sentry sends different shapes: `data.issue` for issue events, `data.event` for alert rules,
    and flat fields for the legacy webhook plugin.
    """
    title = _first(
        payload,
        "data.issue.title",
        "data.event.title",
        "message",
        "event.title",
        "data.error.title",
    )
    if not title:
        return None
    url = _first(
        payload,
        "data.issue.web_url",
        "data.issue.permalink",
        "data.event.web_url",
        "url",
        "data.error.web_url",
    )
    project = _first(payload, "data.issue.project.slug", "data.event.project", "project_name")
    environment = _first(payload, "data.event.environment", "event.environment")
    level = _first(payload, "data.issue.level", "data.event.level", "level") or "error"
    action = payload.get("action", "")
    header = " · ".join(part for part in ("Sentry", project, environment, action) if part)
    lines = [f"<b>{html.escape(header)}</b>", html.escape(title[:500])]
    if url:
        lines.append(f'<a href="{html.escape(url, quote=True)}">{html.escape(url)}</a>')
    return "\n".join(lines), level, f"sentry|{url or title}"
