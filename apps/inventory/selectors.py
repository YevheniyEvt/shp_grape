"""Read-only queries of the inventory app: what can be ordered now and how much of it is left."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from django.db.models import (
    Case,
    Exists,
    IntegerField,
    OuterRef,
    Prefetch,
    QuerySet,
    Sum,
    Value,
    When,
)
from django.utils import timezone

from apps.inventory.models import (
    Product,
    ProductKind,
    SalesWindow,
    StockMovement,
    StockNotification,
    Unit,
)

KIND_ORDER = list(ProductKind.values)


class Reason(StrEnum):
    """Why a product cannot be ordered now."""

    INACTIVE = "inactive"
    OUT_OF_STOCK = "out_of_stock"
    OUT_OF_SEASON = "out_of_season"


@dataclass(frozen=True)
class Offer:
    """A product as the site shows it: price, what is left and whether it can be ordered."""

    product: Product
    available: int
    # Shown as "N left" only when the stock is low; None otherwise.
    stock_left: int | None
    reason: Reason | None

    @property
    def kind(self) -> str:
        return self.product.kind

    @property
    def unit(self) -> Unit:
        return self.product.unit

    @property
    def price(self) -> Decimal:
        return self.product.price

    @property
    def orderable(self) -> bool:
        return self.reason is None


def kind_ordering() -> Case:
    """Sort products as cutting, sapling, grapes."""
    return Case(
        *(When(kind=kind, then=Value(index)) for index, kind in enumerate(KIND_ORDER)),
        output_field=IntegerField(),
    )


def open_kinds(day: date | None = None) -> set[str]:
    """
    Kinds that can be ordered on `day` (today by default), in one query.

    A kind with sales windows is open only inside one of them; a kind without windows is always
    open.
    """
    day = day or timezone.localdate()
    windows = SalesWindow.objects.values_list("kind", "opens_on", "closes_on")
    with_windows, open_now = set(), set()
    for kind, opens_on, closes_on in windows:
        with_windows.add(kind)
        if opens_on <= day <= closes_on:
            open_now.add(kind)
    return (set(KIND_ORDER) - with_windows) | open_now


def offer(product: Product, kinds_open: set[str]) -> Offer:
    available = max(product.available, 0)
    if not product.is_active:
        reason: Reason | None = Reason.INACTIVE
    elif product.kind not in kinds_open:
        reason = Reason.OUT_OF_SEASON
    elif available <= 0:
        reason = Reason.OUT_OF_STOCK
    else:
        reason = None
    stock_left = available if 0 < available <= product.low_stock_threshold else None
    return Offer(product, available, stock_left, reason)


def active_products_prefetch() -> Prefetch:
    """Prefetch the products on sale of varieties into `variety.active_products`, in kind order."""
    return Prefetch(
        "products",
        queryset=Product.objects.active().order_by(kind_ordering()),
        to_attr="active_products",
    )


def variety_offers(variety, kinds_open: set[str]) -> list[Offer]:
    """Offers of a variety prefetched with `active_products_prefetch()`."""
    return [offer(product, kinds_open) for product in variety.active_products]


def in_stock_exists() -> Exists:
    """An `Exists` for varieties: some product on sale has free stock."""
    return Exists(Product.objects.in_stock().filter(variety=OuterRef("pk")))


def kind_exists(kind: str) -> Exists:
    """An `Exists` for varieties: a product of `kind` is on sale."""
    return Exists(Product.objects.active().filter(variety=OuterRef("pk"), kind=kind))


def low_stock_products() -> QuerySet[Product]:
    """Products on sale whose free stock is at or below their threshold, the emptiest first."""
    return (
        Product.objects.low_stock()
        .filter(variety__is_published=True)
        .select_related("variety")
        .order_by("on_hand", "pk")
    )


def waiting_notifications() -> QuerySet[StockNotification]:
    """Back-in-stock requests that are not answered yet."""
    return StockNotification.objects.filter(notified_at__isnull=True)


def current_windows(day: date | None = None) -> QuerySet[SalesWindow]:
    """Sales windows that are open or start later, the nearest first."""
    return SalesWindow.objects.current_and_upcoming(day or timezone.localdate())


def journal_totals(product: Product) -> tuple[int, int]:
    """The (on hand, reserved) counters as the sum of the product's journal."""
    totals = StockMovement.objects.filter(product=product).aggregate(
        on_hand=Sum("on_hand_delta", default=0), reserved=Sum("reserved_delta", default=0)
    )
    return totals["on_hand"], totals["reserved"]


@dataclass(frozen=True)
class OrderStock:
    """How much of a product an order holds: reserved, and already shipped."""

    reserved: int = 0
    shipped: int = 0


def order_stock(order_id: int, product_ids: Iterable[int]) -> dict[int, OrderStock]:
    """What the order holds of each product, from the journal."""
    rows = (
        StockMovement.objects.filter(order_id=order_id, product_id__in=list(product_ids))
        .values("product_id")
        .annotate(
            reserved=Sum("reserved_delta", default=0), on_hand=Sum("on_hand_delta", default=0)
        )
    )
    return {
        row["product_id"]: OrderStock(reserved=row["reserved"], shipped=-row["on_hand"])
        for row in rows
    }
