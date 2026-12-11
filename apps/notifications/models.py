"""
Email settings edited in the admin, the staff who get notifications, and failed deliveries.

The SMTP password is stored encrypted (django-fernet-encrypted-fields: a key derived from
`SECRET_KEY` and `SALT_KEY`). Failed deliveries keep no addresses and no message text.
"""

from email.utils import formataddr

from django.db import models
from django.utils.translation import gettext_lazy as _
from encrypted_fields.fields import EncryptedCharField
from solo.models import SingletonModel

from apps.core.models import TimeStampedModel

# Reserved for documentation and tests (RFC 2606, RFC 6761): mail there always bounces.
TEST_DOMAINS = ("example.com", "example.org", "example.net")
TEST_TLDS = (".test", ".example", ".invalid", ".localhost")


def is_deliverable(email: str) -> bool:
    """False for an address in a reserved test domain (demo placeholders)."""
    domain = email.rpartition("@")[2].lower()
    return domain not in TEST_DOMAINS and not domain.endswith(TEST_TLDS)


class Security(models.TextChoices):
    TLS = "tls", _("STARTTLS (port 587)")
    SSL = "ssl", _("SSL (port 465)")
    NONE = "none", _("none")


class StaffEvent(models.TextChoices):
    """What the owner and the managers can be told about."""

    ORDER = "order", _("new order")
    PREORDER = "preorder", _("new pre-order")
    CONTACT = "contact", _("contact form message")


class CustomerEvent(models.TextChoices):
    """Emails to customers; each kind is turned on or off in the mail settings."""

    ORDER = "order", _("order confirmation")
    STATUS = "status", _("order status change")
    BACK_IN_STOCK = "back_in_stock", _("back in stock")


class MailSettings(TimeStampedModel, SingletonModel):
    """The mailbox the site sends from (a single row). Gmail values are the defaults."""

    host = models.CharField(_("SMTP server"), max_length=200, default="smtp.gmail.com")
    port = models.PositiveIntegerField(_("port"), default=587)
    security = models.CharField(
        _("encryption"), max_length=4, choices=Security.choices, default=Security.TLS
    )
    username = models.CharField(
        _("login"), max_length=200, blank=True, help_text=_("For Gmail: the full Gmail address.")
    )
    password = EncryptedCharField(
        _("password"),
        max_length=200,
        blank=True,
        # The encrypted field stores an empty value as NULL.
        null=True,
        help_text=_("For Gmail: an app password (16 letters), not the account password."),
    )
    from_name = models.CharField(
        _("sender name"),
        max_length=100,
        blank=True,
        help_text=_("Shown to recipients, e.g. the site name."),
    )
    from_email = models.EmailField(
        _("sender address"),
        blank=True,
        help_text=_("Leave empty to send from the login address (required by Gmail)."),
    )

    # Emails to customers
    customer_order = models.BooleanField(_("order confirmation"), default=True)
    customer_status = models.BooleanField(
        _("order status changes"),
        default=True,
        help_text=_("Confirmed, shipped and cancelled orders."),
    )
    customer_back_in_stock = models.BooleanField(_("back in stock"), default=True)

    class Meta:
        verbose_name = _("mail settings")

    def __str__(self) -> str:
        return str(_("Mail settings"))

    @property
    def is_configured(self) -> bool:
        """The site sends through this mailbox only when it can log in."""
        return bool(self.host and self.port and self.username and self.password)

    @property
    def sender(self) -> str:
        return formataddr((self.from_name, self.from_email or self.username))

    def sends_to_customers(self, event: str) -> bool:
        return {
            CustomerEvent.ORDER: self.customer_order,
            CustomerEvent.STATUS: self.customer_status,
            CustomerEvent.BACK_IN_STOCK: self.customer_back_in_stock,
        }[CustomerEvent(event)]


class NotificationRecipient(TimeStampedModel):
    """An owner or manager address and the events it is told about."""

    email = models.EmailField(_("email"), unique=True)
    name = models.CharField(_("name"), max_length=100, blank=True)
    is_active = models.BooleanField(_("active"), default=True)
    orders = models.BooleanField(_("orders"), default=True)
    preorders = models.BooleanField(_("pre-orders"), default=True)
    messages = models.BooleanField(_("contact form messages"), default=True)

    class Meta:
        verbose_name = _("recipient")
        verbose_name_plural = _("recipients")
        ordering = ["email"]

    def __str__(self) -> str:
        return f"{self.name} <{self.email}>" if self.name else self.email


EVENT_FIELDS = {
    StaffEvent.ORDER: "orders",
    StaffEvent.PREORDER: "preorders",
    StaffEvent.CONTACT: "messages",
}


class EmailFailure(models.Model):
    """An email that could not be sent after all attempts. No addresses, no text."""

    created_at = models.DateTimeField(_("time"), auto_now_add=True)
    event = models.CharField(_("email"), max_length=100)
    attempts = models.PositiveSmallIntegerField(_("attempts"))
    error = models.CharField(_("error"), max_length=200)

    class Meta:
        verbose_name = _("failed email")
        verbose_name_plural = _("failed emails")
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.event}: {self.error}"
