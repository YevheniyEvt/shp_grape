"""Back-in-stock emails for customers who asked to be told when a product returns."""

from django.conf import settings
from django.utils import timezone, translation
from django.utils.translation import gettext as _

from apps.inventory.models import Product, StockNotification
from apps.notifications import services as notifications
from apps.notifications.models import CustomerEvent, MailSettings


def product_url(product: Product, language: str) -> str:
    prefix = "" if language == settings.LANGUAGE_CODE else f"/{language}"
    return f"{settings.FRONTEND_URL}{prefix}/catalog/{product.variety.slug}"


def send_back_in_stock(product_id: int) -> int:
    """
    Email everyone waiting for the product, if it still has free stock; returns the number sent.

    Each request is answered once: a queued one is marked and a new request can follow it.
    While these emails are turned off in the mail settings, the requests wait.
    """
    if not MailSettings.get_solo().customer_back_in_stock:
        return 0
    product = Product.objects.select_related("variety").filter(pk=product_id).first()
    if product is None or not product.is_active or product.available <= 0:
        return 0
    sent = 0
    pending = StockNotification.objects.filter(product=product, notified_at__isnull=True)
    for notification in pending:
        with translation.override(notification.language):
            context = {
                "product": product,
                "variety_name": product.variety.name,
                "kind": product.get_kind_display(),
                "url": product_url(product, notification.language),
            }
        ok = notifications.notify_customer(
            CustomerEvent.BACK_IN_STOCK,
            "inventory/email/back_in_stock",
            notification.email,
            notification.language,
            lambda: _("%(variety)s is back in stock") % {"variety": product.variety.name},
            context,
        )
        if ok:
            StockNotification.objects.filter(pk=notification.pk).update(notified_at=timezone.now())
            sent += 1
    return sent
