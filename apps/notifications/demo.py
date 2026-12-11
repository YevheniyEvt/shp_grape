"""
Demo mail data: a real address of the developer gets the staff notifications.

The demo site email is a placeholder in a reserved domain: mail sent there bounces, and Gmail
answers each staff notification with a delivery failure. The recipient is the site email or
the superuser email from `.env` (`DJANGO_SUPERUSER_EMAIL`), the first one that is real.
"""

import os

from apps.content.models import SiteSettings
from apps.notifications.models import NotificationRecipient, is_deliverable


def seed_recipient() -> NotificationRecipient | None:
    """Make the first real address a recipient; returns it if created."""
    candidates = [SiteSettings.get_solo().email, os.environ.get("DJANGO_SUPERUSER_EMAIL", "")]
    email = next((email for email in candidates if email and is_deliverable(email)), "")
    if not email:
        return None
    recipient, created = NotificationRecipient.objects.get_or_create(email=email)
    return recipient if created else None
