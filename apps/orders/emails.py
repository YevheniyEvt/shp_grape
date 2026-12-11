"""
Email notifications about orders, pre-orders and contact messages.

Staff (the recipients from the mail settings) always get Ukrainian emails, like the admin; the
customer gets them in the language the order was placed in. Emails are rendered here and sent
in the background (`apps.notifications`): a failure never breaks the request, the data is
already saved and visible in the admin.
"""

from django.conf import settings
from django.urls import reverse
from django.utils.translation import gettext as _

from apps.notifications import services as notifications
from apps.notifications.models import CustomerEvent, StaffEvent
from apps.orders.models import ContactMessage, Order, PreOrder

# Statuses the customer is told about; "new" is the order confirmation, "done" needs no email.
STATUS_EMAILS = (Order.Status.CONFIRMED, Order.Status.SHIPPED, Order.Status.CANCELLED)


def admin_url(obj: Order | PreOrder | ContactMessage) -> str:
    meta = obj._meta
    path = reverse(f"admin:{meta.app_label}_{meta.model_name}_change", args=[obj.pk])
    return f"{settings.BACKEND_URL.rstrip('/')}{path}"


def send_order_emails(order_id: int) -> None:
    """Notify the staff about a new order and send the customer a confirmation."""
    order = Order.objects.prefetch_related("items").get(pk=order_id)
    context = {"order": order, "items": list(order.items.all())}
    notifications.notify_staff(
        StaffEvent.ORDER,
        "orders/email/order_owner",
        lambda: _("New order %(number)s") % {"number": order.number},
        context | {"admin_url": admin_url(order)},
        reply_to=order.email,
    )
    notifications.notify_customer(
        CustomerEvent.ORDER,
        "orders/email/order_customer",
        order.email,
        order.language,
        lambda: _("Order %(number)s") % {"number": order.number},
        context,
    )


def send_status_email(order_id: int, status: str) -> None:
    """Tell the customer that the order was confirmed, shipped or cancelled."""
    if status not in STATUS_EMAILS:
        return
    order = Order.objects.prefetch_related("items").get(pk=order_id)
    notifications.notify_customer(
        CustomerEvent.STATUS,
        "orders/email/order_status",
        order.email,
        order.language,
        lambda: (
            _("Order %(number)s: %(status)s")
            % {"number": order.number, "status": Order.Status(status).label}
        ),
        {"order": order, "items": list(order.items.all()), "status": status},
    )


def send_preorder_email(preorder_id: int) -> None:
    """Notify the staff about a new pre-order."""
    preorder = PreOrder.objects.get(pk=preorder_id)
    notifications.notify_staff(
        StaffEvent.PREORDER,
        "orders/email/preorder_owner",
        lambda: _("New pre-order from %(name)s") % {"name": preorder.full_name},
        {"preorder": preorder, "admin_url": admin_url(preorder)},
        reply_to=preorder.email,
    )


def send_contact_email(message_id: int) -> None:
    """Forward a contact form message to the staff; replying answers the visitor."""
    message = ContactMessage.objects.get(pk=message_id)
    notifications.notify_staff(
        StaffEvent.CONTACT,
        "orders/email/contact_owner",
        lambda: (
            _("Message from the website: %(subject)s")
            % {"subject": message.subject or message.name}
        ),
        {"message": message, "admin_url": admin_url(message)},
        reply_to=message.email,
    )
