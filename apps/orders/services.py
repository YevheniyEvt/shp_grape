"""State-changing operations of the orders app."""

import secrets
from collections.abc import Sequence
from decimal import Decimal
from functools import partial
from typing import Any

from django.db import IntegrityError, transaction
from django.utils import timezone, translation
from simple_history.utils import bulk_update_with_history

from apps.catalog.selectors import published_varieties
from apps.inventory import services as stock
from apps.inventory.models import Product
from apps.inventory.services import NONE, RESERVED, SHIPPED
from apps.orders import emails
from apps.orders.models import ContactMessage, Order, OrderItem, PreOrder
from apps.orders.selectors import CartItem, CartLine, check_items

NUMBER_ATTEMPTS = 10


class OrderRejected(Exception):
    """Some items cannot be ordered: unknown, out of stock, or their price has changed."""

    def __init__(self, lines: Sequence[CartLine]) -> None:
        # All checked lines, so the client can refresh the whole cart.
        self.lines = list(lines)
        problems = sum(1 for line in lines if line.problem)
        super().__init__(f"{problems} item(s) cannot be ordered")


def new_order_number() -> str:
    """A short human-readable number: the date and four random digits, e.g. `261123-4821`."""
    return f"{timezone.localdate():%y%m%d}-{1000 + secrets.randbelow(9000)}"


def _save_with_number(order: Order) -> None:
    for _attempt in range(NUMBER_ATTEMPTS):
        order.number = new_order_number()
        try:
            with transaction.atomic():
                order.save()
        except IntegrityError:
            if Order.objects.filter(number=order.number).exists():
                continue
            raise
        return
    raise RuntimeError("Could not generate a unique order number")


@transaction.atomic
def place_order(customer: dict[str, Any], items: Sequence[CartItem], language: str) -> Order:
    """
    Create an order from cart items after checking them against the catalog and the stock.

    The products are locked until the transaction ends, so the price and the stock the order is
    checked against cannot change halfway, and two customers can never take the same last unit.
    Names, units and prices are copied into the items and the ordered quantities are reserved.
    Raises `OrderRejected` when any item is unknown, unavailable, short of stock or has a
    different price. Emails are sent after the commit.
    """
    products = Product.objects.select_for_update(of=("self",)).order_by("pk")
    lines = check_items(items, published_varieties(), products)
    if any(line.problem for line in lines):
        raise OrderRejected(lines)

    order = Order(**customer, language=language)
    order.total = sum((line.line_total for line in lines), Decimal(0))
    _save_with_number(order)
    with translation.override(language):
        OrderItem.objects.bulk_create(
            OrderItem(
                order=order,
                variety=line.variety,
                variety_name=line.variety.name,
                kind=line.item.kind,
                unit=line.unit,
                quantity=line.item.quantity,
                unit_price=line.price,
            )
            for line in lines
        )
    stock.sync_order(order, {line.product.pk: line.item.quantity for line in lines}, RESERVED)
    transaction.on_commit(partial(emails.send_order_emails, order.pk))
    return order


@transaction.atomic
def create_preorder(data: dict[str, Any], language: str) -> PreOrder:
    preorder = PreOrder.objects.create(**data, language=language)
    transaction.on_commit(partial(emails.send_preorder_email, preorder.pk))
    return preorder


@transaction.atomic
def create_contact_message(data: dict[str, Any], language: str) -> ContactMessage:
    message = ContactMessage.objects.create(**data, language=language)
    transaction.on_commit(partial(emails.send_contact_email, message.pk))
    return message


# What the stock holds for an order of each status.
STOCK_STATES = {
    Order.Status.NEW: RESERVED,
    Order.Status.CONFIRMED: RESERVED,
    Order.Status.SHIPPED: SHIPPED,
    Order.Status.DONE: SHIPPED,
    Order.Status.CANCELLED: NONE,
}


def ordered_products(order: Order) -> dict[int, int]:
    """Product ids and quantities of the order's items (items of deleted varieties are skipped)."""
    items = order.items.filter(variety__isnull=False).values_list("variety_id", "kind", "quantity")
    wanted: dict[tuple[int, str], int] = {}
    for variety_id, kind, quantity in items:
        wanted[(variety_id, kind)] = wanted.get((variety_id, kind), 0) + quantity
    products = Product.objects.filter(variety_id__in={v for v, _k in wanted})
    return {
        product.pk: wanted[(product.variety_id, product.kind)]
        for product in products
        if (product.variety_id, product.kind) in wanted
    }


def sync_order_stock(order: Order, *, user=None) -> None:
    """Reserve, release, ship or return the order's goods to match its status."""
    stock.sync_order(order, ordered_products(order), STOCK_STATES[order.status], user=user)


def status_changed(order: Order, *, user=None) -> None:
    """Follow a new order status: move the stock now, email the customer after the commit."""
    sync_order_stock(order, user=user)
    transaction.on_commit(partial(emails.send_status_email, order.pk, order.status))


def set_status(queryset, status: str, *, user=None) -> int:
    """
    Change the status of the given orders or pre-orders (an admin action).

    For orders the stock follows (cancelling releases the reserve, shipping writes the goods
    off) and the customer is emailed about the new status. Raises `StockError` (and changes
    nothing) when a cancelled order cannot be reserved again.
    """
    with transaction.atomic():
        # A plain queryset: the admin one has aggregates, which cannot be locked.
        rows = queryset.model.objects.filter(pk__in=list(queryset.values_list("pk", flat=True)))
        objects = list(rows.exclude(status=status).select_for_update())
        for obj in objects:
            obj.status, obj.updated_at = status, timezone.now()
            if isinstance(obj, Order):
                status_changed(obj, user=user)
        fields = ["status", "updated_at"]
        if hasattr(queryset.model, "history"):
            return bulk_update_with_history(objects, queryset.model, fields)
        return queryset.model.objects.bulk_update(objects, fields)
