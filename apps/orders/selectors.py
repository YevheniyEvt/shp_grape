"""Read-only queries of the orders app: cart checks, dashboard figures and the picking list."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from decimal import Decimal
from enum import StrEnum

from django.db.models import Count, QuerySet, Sum
from django.utils import timezone

from apps.catalog.models import Variety
from apps.catalog.selectors import card_photos_prefetch, published_varieties
from apps.orders.models import (
    MAX_ITEM_QUANTITY,
    ContactMessage,
    Order,
    OrderItem,
    PreOrder,
    ProductKind,
)


class Problem(StrEnum):
    """Why a cart item cannot be ordered as it is."""

    NOT_FOUND = "not_found"
    UNAVAILABLE = "unavailable"
    PRICE_CHANGED = "price_changed"


@dataclass(frozen=True)
class CartItem:
    """An item as the client sends it: what, how many and (optionally) the price it showed."""

    slug: str
    kind: str
    quantity: int
    price: Decimal | None = None


@dataclass(frozen=True)
class CartLine:
    """A cart item checked against the current catalog."""

    item: CartItem
    variety: Variety | None
    price: Decimal | None
    available: bool
    problem: Problem | None

    @property
    def line_total(self) -> Decimal:
        return (self.price or Decimal(0)) * self.item.quantity


def merge_items(items: Iterable[CartItem]) -> list[CartItem]:
    """Join repeated (variety, kind) items, keeping the first price and capping the quantity."""
    merged: dict[tuple[str, str], CartItem] = {}
    for item in items:
        key = (item.slug, item.kind)
        if key in merged:
            first = merged[key]
            quantity = min(first.quantity + item.quantity, MAX_ITEM_QUANTITY)
            merged[key] = CartItem(item.slug, item.kind, quantity, first.price)
        else:
            merged[key] = item
    return list(merged.values())


def offer(variety: Variety, kind: str) -> tuple[Decimal | None, bool]:
    """The current price of `kind` for `variety` and whether it can be ordered."""
    if kind == ProductKind.CUTTING:
        price, in_stock = variety.cutting_price, variety.cutting_available
    else:
        price, in_stock = variety.sapling_price, variety.sapling_available
    return price, in_stock and price is not None


def check_items(items: Iterable[CartItem], varieties: QuerySet[Variety]) -> list[CartLine]:
    """
    Check every item against `varieties` (published ones, by slug).

    A price sent by the client that differs from the current one is a `price_changed` problem,
    so the customer always confirms the price they pay.
    """
    items = merge_items(items)
    by_slug = {
        variety.slug: variety for variety in varieties.filter(slug__in={i.slug for i in items})
    }
    lines = []
    for item in items:
        variety = by_slug.get(item.slug)
        if variety is None:
            lines.append(CartLine(item, None, None, False, Problem.NOT_FOUND))
            continue
        price, available = offer(variety, item.kind)
        if not available:
            problem: Problem | None = Problem.UNAVAILABLE
        elif item.price is not None and item.price != price:
            problem = Problem.PRICE_CHANGED
        else:
            problem = None
        lines.append(CartLine(item, variety, price, available, problem))
    return lines


def cart_lines(items: Iterable[CartItem]) -> list[CartLine]:
    """Check cart items for the cart page: current names, prices, availability and photos."""
    return check_items(items, published_varieties().prefetch_related(card_photos_prefetch()))


def new_orders() -> QuerySet[Order]:
    return Order.objects.filter(status=Order.Status.NEW)


def new_preorders() -> QuerySet[PreOrder]:
    return PreOrder.objects.filter(status=PreOrder.Status.NEW)


def new_messages() -> QuerySet[ContactMessage]:
    return ContactMessage.objects.filter(is_processed=False)


def _period_start(days: int) -> datetime:
    """Midnight (site time zone) of the first of the last `days` days, today included."""
    first_day = timezone.localdate() - timedelta(days=days - 1)
    return timezone.make_aware(datetime.combine(first_day, time.min))


@dataclass(frozen=True)
class PeriodTotals:
    count: int
    total: Decimal


def period_totals(days: int) -> PeriodTotals:
    """Number and sum of the orders of the last `days` days, cancelled ones excluded."""
    row = (
        Order.objects.filter(created_at__gte=_period_start(days))
        .exclude(status=Order.Status.CANCELLED)
        .aggregate(count=Count("pk"), total=Sum("total"))
    )
    return PeriodTotals(row["count"], row["total"] or Decimal(0))


def top_varieties(days: int = 30, limit: int = 5) -> list[dict]:
    """The most ordered varieties by quantity; cancelled orders do not count."""
    rows = (
        OrderItem.objects.filter(order__created_at__gte=_period_start(days), variety__isnull=False)
        .exclude(order__status=Order.Status.CANCELLED)
        .order_by()
        .values("variety")
        .annotate(quantity=Sum("quantity"))
        .order_by("-quantity", "variety")[:limit]
    )
    names = Variety.objects.in_bulk([row["variety"] for row in rows])
    return [{"name": names[row["variety"]].name, "quantity": row["quantity"]} for row in rows]


@dataclass(frozen=True)
class PickingLine:
    name: str
    kind: str
    quantity: int


def picking_list(orders: Iterable[Order]) -> list[PickingLine]:
    """
    How many cuttings and saplings of every variety to prepare for `orders` (items prefetched).

    Items of the same variety are joined even if customers ordered in different languages; the
    current variety name is used, or the name from the order when the variety was deleted.
    """
    quantities: dict[tuple[str, str], int] = {}
    for order in orders:
        for item in order.items.all():
            name = item.variety.name if item.variety else item.variety_name
            key = (name, item.kind)
            quantities[key] = quantities.get(key, 0) + item.quantity
    lines = [PickingLine(name, kind, quantity) for (name, kind), quantity in quantities.items()]
    return sorted(lines, key=lambda line: (line.name.casefold(), line.kind))
