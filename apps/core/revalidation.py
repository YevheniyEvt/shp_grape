"""
On-demand revalidation of the Next.js cache.

A saved object marks a cache tag ("catalog" or "content") after the commit. Marks made within a
short delay are sent as one request from a background thread, so an import of 400 rows makes one
call and the admin never waits for the frontend. A failure is only logged: the pages refresh by
themselves in a few minutes.
"""

import logging
import threading
from typing import Any

import httpx
from django.conf import settings
from django.db import transaction
from django.db.models.signals import post_delete, post_save

logger = logging.getLogger(__name__)

CATALOG = "catalog"
CONTENT = "content"

DELAY_SECONDS = 0.2
TIMEOUT_SECONDS = 3.0

_lock = threading.Lock()
_pending: set[str] = set()


def is_enabled() -> bool:
    return bool(settings.REVALIDATE_URL and settings.REVALIDATE_SECRET)


def send(tags: list[str]) -> bool:
    """Ask the frontend to drop the cached data of `tags`; True when it agreed."""
    try:
        response = httpx.post(
            settings.REVALIDATE_URL,
            json={"tags": tags},
            headers={"X-Revalidate-Secret": settings.REVALIDATE_SECRET},
            timeout=TIMEOUT_SECONDS,
        )
        response.raise_for_status()
    except httpx.HTTPError as error:
        # A warning, not an error: the site works without it, no alert is needed.
        logger.warning("Frontend revalidation failed: %s", type(error).__name__)
        return False
    return True


def flush() -> None:
    """Send everything marked so far."""
    with _lock:
        tags = sorted(_pending)
        _pending.clear()
    if tags:
        send(tags)


def _mark(tag: str) -> None:
    with _lock:
        first = not _pending
        _pending.add(tag)
    if first:
        # Not a daemon: a management command waits for the request before it exits.
        threading.Timer(DELAY_SECONDS, flush).start()


def revalidate(tag: str) -> None:
    """Refresh the pages that use `tag` once the current transaction is committed."""
    if is_enabled():
        transaction.on_commit(lambda: _mark(tag))


def connect(models: list[type], tag: str) -> None:
    """Revalidate `tag` whenever an object of `models` is saved or deleted."""

    def handler(sender: Any, **kwargs: Any) -> None:
        revalidate(tag)

    for model in models:
        for signal in (post_save, post_delete):
            signal.connect(
                handler, sender=model, weak=False, dispatch_uid=f"revalidate-{model._meta.label}"
            )
