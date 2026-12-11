"""
The site's email backend: the mailbox from the admin, or the fallback from the environment.

`MAILERS["default"]` points here, so every email of the project (notifications, password reset)
uses the mail settings saved in the admin, read on each send: a change works without a restart.
Until the mailbox is set up, messages go to the fallback backend (the console in development).
"""

from collections.abc import Sequence

from django.conf import settings
from django.core.mail import EmailMessage
from django.core.mail.backends.base import BaseEmailBackend
from django.core.mail.backends.smtp import EmailBackend as SMTPBackend
from django.utils.module_loading import import_string

from apps.notifications.models import MailSettings, Security

SMTP_TIMEOUT = 20  # seconds; a stuck server must not hold a worker forever

DEFAULT_FALLBACK = "django.core.mail.backends.console.EmailBackend"


def smtp_backend(config: MailSettings, alias: str | None = None) -> SMTPBackend:
    """An SMTP connection with the saved settings (also used by the test email)."""
    return SMTPBackend(
        alias=alias or "default",
        host=config.host,
        port=config.port,
        username=config.username,
        password=config.password,
        use_tls=config.security == Security.TLS,
        use_ssl=config.security == Security.SSL,
        timeout=SMTP_TIMEOUT,
    )


class SiteEmailBackend(BaseEmailBackend):
    def __init__(self, *, fallback: str = DEFAULT_FALLBACK, **kwargs) -> None:
        super().__init__(**kwargs)
        self.fallback = fallback

    def send_messages(self, email_messages: Sequence[EmailMessage]) -> int:
        if not email_messages:
            return 0
        config = MailSettings.get_solo()
        if not config.is_configured:
            backend = import_string(self.fallback)(alias=self.alias)
            return backend.send_messages(email_messages)
        # Gmail rejects other senders: the default sender becomes the configured one.
        for message in email_messages:
            if message.from_email in (None, "", settings.DEFAULT_FROM_EMAIL):
                message.from_email = config.sender
        return smtp_backend(config, self.alias).send_messages(email_messages)
