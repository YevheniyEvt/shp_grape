"""
Plain-language explanations of mail errors for the admin.

Server replies may quote addresses, so only the error type and the SMTP code are ever kept.
"""

import smtplib
import socket
import ssl

from django.utils.translation import gettext as _


def technical(error: Exception) -> str:
    """The error type and SMTP code, e.g. `SMTPAuthenticationError 535`."""
    code = getattr(error, "smtp_code", None)
    return f"{type(error).__name__} {code}" if code else type(error).__name__


def explain(error: Exception) -> str:
    """What went wrong and what to check, in the active language."""
    if isinstance(error, smtplib.SMTPAuthenticationError):
        return _(
            "The server did not accept the login or the password. For Gmail use an app "
            "password, not the account password."
        )
    if isinstance(error, smtplib.SMTPServerDisconnected):
        # Gmail drops the connection after a malformed login instead of replying 535.
        return _(
            "The server closed the connection. Check the login and the password (for Gmail "
            "an app password of 16 letters) and the encryption."
        )
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        return _("The server refused the recipient address.")
    if isinstance(error, smtplib.SMTPSenderRefused):
        return _("The server refused the sender address. For Gmail leave it empty.")
    if isinstance(error, ssl.SSLError | smtplib.SMTPNotSupportedError):
        return _("The encryption does not match the port: STARTTLS uses 587, SSL uses 465.")
    if isinstance(error, socket.gaierror):
        return _("The SMTP server name is not found. Check the server address.")
    if isinstance(error, TimeoutError | ConnectionError | smtplib.SMTPConnectError):
        return _(
            "Cannot connect to the SMTP server. Check the server, the port and the encryption."
        )
    return _("The email could not be sent.")


def describe(error: Exception) -> str:
    """The explanation with the technical details, short enough for `EmailFailure.error`."""
    return f"{explain(error)} ({technical(error)})"[:200]
