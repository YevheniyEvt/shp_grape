"""
Background delivery of rendered emails, with retries.

The message is rendered when the event happens and the task only sends it, so a retry sends
exactly the same text. A temporary failure is retried with a growing pause (when the task
backend can defer); a permanent one (wrong password, refused address) or the last attempt is
recorded in `EmailFailure` and logged by the event name only, never with addresses.
"""

import logging
import smtplib
from datetime import timedelta
from typing import Any

from django.core.mail import EmailMultiAlternatives
from django.tasks import task, task_backends
from django.utils import timezone

from apps.notifications import errors
from apps.notifications.models import EmailFailure

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
FIRST_PAUSE = timedelta(minutes=1)

PERMANENT_ERRORS = (
    smtplib.SMTPAuthenticationError,
    smtplib.SMTPRecipientsRefused,
    smtplib.SMTPSenderRefused,
)


def retry_pause(attempt: int) -> timedelta:
    """1 minute after the first attempt, 5 after the second."""
    return FIRST_PAUSE * 5 ** (attempt - 1)


@task
def deliver(event: str, message: dict[str, Any], attempt: int = 1) -> None:
    """Send one rendered email: `subject`, `body`, `html`, `to`, `reply_to`."""
    email = EmailMultiAlternatives(
        subject=message["subject"],
        body=message["body"],
        to=message["to"],
        reply_to=message.get("reply_to") or None,
    )
    if message.get("html"):
        email.attach_alternative(message["html"], "text/html")
    try:
        email.send()
    except Exception as error:
        handle_failure(event, message, attempt, error)


def handle_failure(event: str, message: dict[str, Any], attempt: int, error: Exception) -> None:
    can_defer = task_backends[deliver.backend].supports_defer
    if not isinstance(error, PERMANENT_ERRORS) and attempt < MAX_ATTEMPTS and can_defer:
        run_after = timezone.now() + retry_pause(attempt)
        deliver.using(run_after=run_after).enqueue(event, message, attempt + 1)
        logger.warning("The %s email failed (attempt %d), retrying", event, attempt)
        return
    EmailFailure.objects.create(event=event, attempts=attempt, error=errors.describe(error))
    # The event name and the error type only: addresses and texts stay out of logs and alerts.
    logger.error("Failed to send the %s email: %s", event, errors.technical(error))
