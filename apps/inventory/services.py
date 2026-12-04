"""
State-changing operations of the inventory app.

Every change of a stock locks the product rows first (`select_for_update`, in primary key order
so two transactions never wait for each other), checks the result, updates the counters and
writes the journal, all in one transaction. A product that gets free stock again notifies the
customers waiting for it after the commit.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from functools import partial

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.core import revalidation
from apps.inventory import emails
from apps.inventory.models import Product, StockMovement, StockNotification
from apps.inventory.selectors import OrderStock, order_stock

Type = StockMovement.Type


class StockError(Exception):
    """A change would make a stock negative or reserve more than is on hand."""

    def __init__(self, product: Product, message: str) -> None:
        self.product = product
        super().__init__(message)


@dataclass(frozen=True)
class Change:
    """One planned movement: which product, what type and how the counters change."""

    product_id: int
    type: str
    on_hand: int = 0
    reserved: int = 0


def lock(product_ids: Iterable[int]) -> dict[int, Product]:
    """Lock the products until the end of the transaction, in a fixed order."""
    products = Product.objects.select_for_update().filter(pk__in=set(product_ids)).order_by("pk")
    return {product.pk: product for product in products}


def _apply(product: Product, change: Change, *, order=None, user=None, comment: str = "") -> None:
    on_hand = product.on_hand + change.on_hand
    reserved = product.reserved + change.reserved
    if on_hand < 0:
        raise StockError(product, _("Not enough %(product)s on hand.") % {"product": product})
    if reserved < 0:
        raise StockError(product, _("%(product)s has no such reserve.") % {"product": product})
    if reserved > on_hand:
        raise StockError(
            product,
            _("Only %(count)d of %(product)s can be reserved.")
            % {"count": max(product.available, 0), "product": product},
        )
    was_available = product.available > 0
    product.on_hand, product.reserved = on_hand, reserved
    Product.objects.filter(pk=product.pk).update(
        on_hand=on_hand, reserved=reserved, updated_at=timezone.now()
    )
    StockMovement.objects.create(
        product=product,
        type=change.type,
        on_hand_delta=change.on_hand,
        reserved_delta=change.reserved,
        order=order,
        user=user,
        comment=comment,
    )
    if not was_available and product.available > 0:
        transaction.on_commit(partial(emails.send_back_in_stock, product.pk))


def apply(changes: Iterable[Change], *, order=None, user=None, comment: str = "") -> None:
    """Apply movements of several products at once; any error cancels all of them."""
    changes = [change for change in changes if change.on_hand or change.reserved]
    if not changes:
        return
    with transaction.atomic():
        products = lock(change.product_id for change in changes)
        for change in changes:
            _apply(products[change.product_id], change, order=order, user=user, comment=comment)
        revalidation.revalidate(revalidation.CATALOG)


def receive(product: Product, quantity: int, *, user=None, comment: str = "") -> None:
    """Goods arrived: the stock on hand grows."""
    _positive(quantity)
    apply([Change(product.pk, Type.RECEIPT, on_hand=quantity)], user=user, comment=comment)


def write_off(product: Product, quantity: int, *, user=None, comment: str = "") -> None:
    """Goods were lost or spoiled: the free stock shrinks (reserves are kept)."""
    _positive(quantity)
    with transaction.atomic():
        current = lock([product.pk])[product.pk]
        if quantity > current.available:
            raise StockError(
                current,
                _("Only %(count)d of %(product)s is free to write off.")
                % {"count": max(current.available, 0), "product": current},
            )
        apply([Change(product.pk, Type.WRITE_OFF, on_hand=-quantity)], user=user, comment=comment)


def count(product: Product, on_hand: int, *, user=None, comment: str = "") -> None:
    """Stocktaking: set the stock on hand to the counted number (not below the reserves)."""
    if on_hand < 0:
        raise ValueError("The counted quantity cannot be negative")
    with transaction.atomic():
        current = lock([product.pk])[product.pk]
        if on_hand < current.reserved:
            raise StockError(
                current,
                _("%(reserved)d of %(product)s are reserved for orders: cancel them first.")
                % {"reserved": current.reserved, "product": current},
            )
        apply(
            [Change(product.pk, Type.COUNT, on_hand=on_hand - current.on_hand)],
            user=user,
            comment=comment,
        )


def _positive(quantity: int) -> None:
    if quantity <= 0:
        raise ValueError("The quantity must be positive")


# What an order of each status holds: nothing, a reserve, or goods already shipped.
NONE, RESERVED, SHIPPED = "none", "reserved", "shipped"


def order_changes(wanted: dict[int, int], held: dict[int, OrderStock], state: str) -> list[Change]:
    """
    Movements that bring an order from what it holds to what its `state` needs.

    `wanted` maps products to the ordered quantities. Shipped goods come back first; then the
    reserve is set to what stays reserved plus what is about to ship; then the goods ship.
    """
    changes = []
    for product_id in sorted(set(wanted) | set(held)):
        quantity = wanted.get(product_id, 0)
        now = held.get(product_id, OrderStock())
        target_reserved = quantity if state == RESERVED else 0
        target_shipped = quantity if state == SHIPPED else 0
        if now.shipped > target_shipped:
            changes.append(Change(product_id, Type.RETURN, on_hand=now.shipped - target_shipped))
        to_ship = max(target_shipped - now.shipped, 0)
        reserve = target_reserved + to_ship - now.reserved
        if reserve > 0:
            changes.append(Change(product_id, Type.RESERVE, reserved=reserve))
        elif reserve < 0:
            changes.append(Change(product_id, Type.RELEASE, reserved=reserve))
        if to_ship:
            changes.append(Change(product_id, Type.SHIPMENT, on_hand=-to_ship, reserved=-to_ship))
    return changes


def sync_order(order, wanted: dict[int, int], state: str, *, user=None) -> None:
    """
    Make the stock match an order: reserve it, release it, ship it or take it back.

    The journal says what the order holds now, so repeating a call changes nothing, and orders
    placed before stock was tracked simply have nothing to release.
    """
    with transaction.atomic():
        # Lock before reading the journal, so a parallel status change waits.
        lock(set(wanted) | _order_products(order))
        held = order_stock(order.pk, set(wanted) | _order_products(order))
        apply(order_changes(wanted, held, state), order=order, user=user)


def _order_products(order) -> set[int]:
    return set(
        StockMovement.objects.filter(order=order).values_list("product_id", flat=True).distinct()
    )


@transaction.atomic
def subscribe(product: Product, email: str, language: str) -> StockNotification:
    """Ask to be emailed when the product is back in stock; repeating a request is harmless."""
    notification, _created = StockNotification.objects.get_or_create(
        product=product,
        email=email.strip().lower(),
        notified_at=None,
        defaults={"language": language},
    )
    return notification
