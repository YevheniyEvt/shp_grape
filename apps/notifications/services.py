"""
Sending notification emails: render now, deliver in the background.

Staff emails (owner, managers) go to every active recipient subscribed to the event, always
in the admin language. Customer emails use the customer's language and can be turned off by
kind in the mail settings. Callers run these after the commit (`transaction.on_commit`).
"""

from collections.abc import Callable
from typing import Any

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils import translation
from django.utils.translation import gettext as _

from apps.content.models import SiteSettings
from apps.notifications import errors, tasks
from apps.notifications.backend import smtp_backend
from apps.notifications.models import (
    EVENT_FIELDS,
    CustomerEvent,
    MailSettings,
    NotificationRecipient,
    StaffEvent,
)


def render(
    template: str, language: str, subject: Callable[[], str], context: dict[str, Any]
) -> dict[str, str]:
    """`<template>.txt` and `.html` with the subject, rendered in `language`."""
    with translation.override(language):
        context = {"site_name": SiteSettings.get_solo().site_name, **context}
        return {
            "subject": subject(),
            "body": render_to_string(f"{template}.txt", context),
            "html": render_to_string(f"{template}.html", context),
        }


def send(
    template: str,
    to: str,
    language: str,
    subject: Callable[[], str],
    context: dict[str, Any],
    reply_to: str = "",
) -> None:
    """Render one email and queue it; `subject` is called with the language active."""
    message = render(template, language, subject, context) | {"to": [to], "reply_to": []}
    if reply_to:
        message["reply_to"] = [reply_to]
    tasks.deliver.enqueue(template, message)


def staff_recipients(event: StaffEvent) -> list[str]:
    field = EVENT_FIELDS[event]
    recipients = NotificationRecipient.objects.filter(is_active=True, **{field: True})
    return list(recipients.values_list("email", flat=True))


def notify_staff(
    event: StaffEvent,
    template: str,
    subject: Callable[[], str],
    context: dict[str, Any],
    reply_to: str = "",
) -> int:
    """One email to each subscribed recipient, in the admin language; returns their number."""
    recipients = staff_recipients(event)
    for email in recipients:
        send(template, email, settings.ADMIN_LANGUAGE_CODE, subject, context, reply_to)
    return len(recipients)


def notify_customer(
    event: CustomerEvent,
    template: str,
    to: str,
    language: str,
    subject: Callable[[], str],
    context: dict[str, Any],
) -> bool:
    """Email a customer unless this kind of email is turned off or there is no address."""
    if not to or not MailSettings.get_solo().sends_to_customers(event):
        return False
    send(template, to, language, subject, context)
    return True


def send_test_email(to: str) -> str | None:
    """
    Send a test email right away through the saved mailbox (not the queue, not the fallback).

    Returns None on success, otherwise an explanation for the admin.
    """
    config = MailSettings.get_solo()
    if not config.is_configured:
        return _("Fill in the login and the password first.")
    message = EmailMultiAlternatives(
        subject=_("Test email from the website"),
        body=_("The mail settings work: the website can send emails."),
        from_email=config.sender,
        to=[to],
    )
    try:
        smtp_backend(config).send_messages([message])
    except Exception as error:
        return errors.describe(error)
    return None


def admin_email(user: AbstractBaseUser) -> str:
    """Where the test email goes: the admin's own address, else the first recipient."""
    if email := getattr(user, "email", ""):
        return email
    first = NotificationRecipient.objects.filter(is_active=True).first()
    return first.email if first else ""
