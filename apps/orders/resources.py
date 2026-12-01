"""Exportable tables of the orders app."""

from typing import Any

from django.utils import timezone
from django.utils.translation import gettext_lazy
from import_export import resources
from import_export.fields import Field

from apps.core.imports import escape_formula
from apps.orders.models import Order, OrderItem


def _naive(order: Order) -> Any:
    # Excel has no time zones: write the site's local time.
    return timezone.localtime(order.created_at).replace(tzinfo=None, microsecond=0)


class SafeExportResource(resources.ModelResource):
    """The cells come from anonymous customers: formulas are escaped."""

    def export_resource(self, instance: Any, selected_fields: Any = None, **kwargs: Any) -> list:
        row = super().export_resource(instance, selected_fields, **kwargs)
        return [escape_formula(value) for value in row]


class OrderResource(SafeExportResource):
    """One row per order."""

    created = Field(column_name="created_at")
    status = Field(attribute="get_status_display", column_name="status")
    items = Field(column_name="items")

    class Meta:
        model = Order
        name = gettext_lazy("Orders")
        fields = (
            "number",
            "created",
            "status",
            "full_name",
            "phone",
            "email",
            "city",
            "delivery_office",
            "comment",
            "items",
            "total",
            "admin_note",
        )

    def filter_export(self, queryset: Any, **kwargs: Any) -> Any:
        return queryset.prefetch_related("items")

    def dehydrate_created(self, order: Order) -> Any:
        return f"{_naive(order):%Y-%m-%d %H:%M}"

    def dehydrate_items(self, order: Order) -> str:
        return "; ".join(str(item) for item in order.items.all())


class OrderItemResource(SafeExportResource):
    """One row per order line, for totals in a spreadsheet."""

    number = Field(attribute="order__number", column_name="number")
    created = Field(column_name="created_at")
    status = Field(attribute="order__get_status_display", column_name="status")
    kind = Field(attribute="get_kind_display", column_name="kind")
    line_total = Field(attribute="line_total", column_name="line_total")

    class Meta:
        model = OrderItem
        name = gettext_lazy("Order items")
        fields = (
            "number",
            "created",
            "status",
            "variety_name",
            "kind",
            "quantity",
            "unit_price",
            "line_total",
        )

    def filter_export(self, queryset: Any, **kwargs: Any) -> Any:
        """The admin passes the filtered orders: export their items."""
        if queryset.model is Order:
            queryset = OrderItem.objects.filter(order__in=queryset.order_by().values("pk"))
        return queryset.select_related("order").order_by("order__created_at", "pk")

    def dehydrate_created(self, item: OrderItem) -> str:
        return f"{_naive(item.order):%Y-%m-%d %H:%M}"
