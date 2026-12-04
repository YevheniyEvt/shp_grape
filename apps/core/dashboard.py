"""The home page of the admin: new requests, order sums, low stock and popular varieties."""

from dataclasses import dataclass
from typing import Any

from django.http import HttpRequest
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.html import format_html
from django.utils.translation import gettext as _

from apps.catalog.selectors import most_viewed_varieties
from apps.core.admin_site import can_view
from apps.core.formats import money
from apps.inventory import selectors as inventory
from apps.orders import selectors as orders
from apps.orders.models import Order

ORDER = "orders.order"
PREORDER = "orders.preorder"
MESSAGE = "orders.contactmessage"
VARIETY = "catalog.variety"
PRODUCT = "inventory.product"
NOTIFICATION = "inventory.stocknotification"
LOW_STOCK_ROWS = 10


@dataclass(frozen=True)
class Card:
    title: str
    value: str
    note: str = ""
    url: str = ""


def _list_url(label: str, query: str = "") -> str:
    return reverse(f"admin:{label.replace('.', '_')}_changelist") + query


def _badge(request: HttpRequest, label: str, count: Any) -> str:
    # The theme hides an empty badge. Counts are not queried for lists the user cannot open.
    return str(count() or "") if can_view(request, label) else ""


def new_orders(request: HttpRequest) -> str:
    return _badge(request, ORDER, orders.new_orders().count)


def new_preorders(request: HttpRequest) -> str:
    return _badge(request, PREORDER, orders.new_preorders().count)


def new_messages(request: HttpRequest) -> str:
    return _badge(request, MESSAGE, orders.new_messages().count)


def low_stock(request: HttpRequest) -> str:
    return _badge(request, PRODUCT, inventory.low_stock_products().count)


def waiting_notifications(request: HttpRequest) -> str:
    return _badge(request, NOTIFICATION, inventory.waiting_notifications().count)


def _money(value: Any) -> str:
    return _("%(sum)s UAH") % {"sum": money(value)}


def cards(request: HttpRequest) -> list[Card]:
    """The figures the user is allowed to see."""
    result = []
    if can_view(request, ORDER):
        result.append(
            Card(
                _("New orders"),
                str(orders.new_orders().count()),
                url=_list_url(ORDER, f"?status__exact={Order.Status.NEW}"),
            )
        )
    if can_view(request, PREORDER):
        result.append(
            Card(
                _("New pre-orders"),
                str(orders.new_preorders().count()),
                url=_list_url(PREORDER, "?status__exact=new"),
            )
        )
    if can_view(request, MESSAGE):
        result.append(
            Card(
                _("New messages"),
                str(orders.new_messages().count()),
                url=_list_url(MESSAGE, "?is_processed__exact=0"),
            )
        )
    if can_view(request, ORDER):
        for days, title in ((7, _("Orders in 7 days")), (30, _("Orders in 30 days"))):
            totals = orders.period_totals(days)
            result.append(
                Card(title, _money(totals.total), _("Orders: %(count)d") % {"count": totals.count})
            )
    return result


def dashboard_callback(request: HttpRequest, context: dict[str, Any]) -> dict[str, Any]:
    """Extra context of `templates/admin/index.html`."""
    context["cards"] = cards(request)
    if can_view(request, ORDER):
        context["recent_orders"] = {
            "headers": [_("Order"), _("Date"), _("Customer"), _("Sum")],
            "rows": [
                [
                    _link(reverse("admin:orders_order_change", args=[order.pk]), order.number),
                    _date(order.created_at),
                    order.full_name,
                    _money(order.total),
                ]
                for order in orders.new_orders()[:8]
            ],
        }
        context["top_ordered"] = {
            "headers": [_("Variety"), _("Ordered, pcs")],
            "rows": [[row["name"], row["quantity"]] for row in orders.top_varieties()],
        }
    if can_view(request, PRODUCT):
        context["low_stock"] = {
            "headers": [_("Product"), _("Free"), _("Reserved")],
            "rows": [
                [
                    _link(reverse("admin:inventory_product_change", args=[p.pk]), str(p)),
                    f"{p.available} {p.get_unit_display()}",
                    p.reserved,
                ]
                for p in inventory.low_stock_products()[:LOW_STOCK_ROWS]
            ],
        }
    if can_view(request, VARIETY):
        context["top_viewed"] = {
            "headers": [_("Variety"), _("Views")],
            "rows": [
                [
                    _link(reverse("admin:catalog_variety_change", args=[variety.pk]), variety.name),
                    variety.views_count,
                ]
                for variety in most_viewed_varieties()
            ],
        }
    return context


def _link(url: str, text: str) -> str:
    return format_html('<a href="{}" class="text-primary-600 font-medium">{}</a>', url, text)


def _date(value: Any) -> str:
    return date_format(timezone.localtime(value), "SHORT_DATETIME_FORMAT")
