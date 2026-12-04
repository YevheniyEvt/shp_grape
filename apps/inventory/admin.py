"""Admin of the inventory: products with their stock, the stock journal, sales windows."""

from collections.abc import Iterable
from typing import Any

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.core.validators import FileExtensionValidator
from django.db.models import F, QuerySet
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils.translation import gettext, ngettext
from django.utils.translation import gettext_lazy as _
from unfold.admin import TabularInline
from unfold.decorators import action, display
from unfold.widgets import (
    UnfoldAdminFileFieldWidget,
    UnfoldAdminIntegerFieldWidget,
    UnfoldAdminSelectWidget,
    UnfoldAdminTextInputWidget,
    UnfoldBooleanWidget,
)

from apps.core.admin import BaseAdmin, TranslatedAdmin
from apps.core.formats import money
from apps.core.imports import XLSX
from apps.core.responses import download
from apps.inventory import services, stock_import
from apps.inventory.models import Product, SalesWindow, StockMovement, StockNotification


def offers_summary(products: Iterable[Product]) -> str:
    """A short line for the variety list: «cutting 30 ₴ · 12 pcs; sapling 120 ₴ · 0 pcs»."""
    parts = [
        f"{p.get_kind_display()} {money(p.price)} · {p.available} {p.get_unit_display()}"
        for p in products
    ]
    return "; ".join(parts) or "—"


class ProductInline(TabularInline):
    """Products of a variety: the price is edited here, the stock only through movements."""

    model = Product
    extra = 0
    fields = ["kind", "price", "is_active", "low_stock_threshold", "on_hand", "reserved", "free"]
    readonly_fields = ["on_hand", "reserved", "free"]
    show_change_link = True

    @admin.display(description=_("free"))
    def free(self, product: Product) -> int | str:
        return product.available if product.pk else "—"


class LowStockFilter(admin.SimpleListFilter):
    title = _("stock")
    parameter_name = "stock"

    def lookups(self, request: HttpRequest, model_admin: Any) -> list:
        return [("low", _("running low")), ("out", _("out of stock"))]

    def queryset(self, request: HttpRequest, queryset: QuerySet) -> QuerySet:
        if self.value() == "low":
            return queryset.filter(on_hand__lte=F("reserved") + F("low_stock_threshold"))
        if self.value() == "out":
            return queryset.filter(on_hand__lte=F("reserved"))
        return queryset


class StockChangeForm(forms.Form):
    """Receipt, write-off or stocktaking of one product."""

    OPERATIONS = [
        ("receipt", _("Receipt: goods arrived")),
        ("write_off", _("Write-off: goods lost or spoiled")),
        ("count", _("Stocktaking: set the counted quantity")),
    ]

    # Plain Django widgets have no unfold styling and blend into the page background.
    operation = forms.ChoiceField(
        label=_("operation"), choices=OPERATIONS, widget=UnfoldAdminSelectWidget
    )
    quantity = forms.IntegerField(
        label=_("quantity"), min_value=0, widget=UnfoldAdminIntegerFieldWidget
    )
    comment = forms.CharField(
        label=_("comment"), max_length=200, required=False, widget=UnfoldAdminTextInputWidget
    )

    def clean(self) -> dict:
        cleaned = super().clean()
        if cleaned.get("operation") != "count" and cleaned.get("quantity") == 0:
            self.add_error("quantity", _("The quantity must be positive."))
        return cleaned


class StockImportForm(forms.Form):
    table = forms.FileField(
        label=_("Table"),
        widget=UnfoldAdminFileFieldWidget(attrs={"accept": ".xlsx,.csv"}),
        validators=[FileExtensionValidator(["xlsx", "csv"])],
        help_text=_(
            "Download the stock table, fill “receive” (goods arrived) or “count” "
            "(stocktaking), change prices if needed and upload it."
        ),
    )
    check_only = forms.BooleanField(
        label=_("Only check the table"),
        required=False,
        initial=True,
        widget=UnfoldBooleanWidget,
        help_text=_("Shows what would change. Untick and choose the file again to apply it."),
    )


class MovementInline(TabularInline):
    model = StockMovement
    extra = 0
    can_delete = False
    max_num = 0
    fields = ["created_at", "type", "on_hand_delta", "reserved_delta", "order", "user", "comment"]
    readonly_fields = fields
    ordering = ["-created_at", "-pk"]
    per_page = 20

    def get_queryset(self, request: HttpRequest) -> QuerySet:
        return super().get_queryset(request).select_related("order", "user")


@admin.register(Product)
class ProductAdmin(BaseAdmin):
    list_display = [
        "variety",
        "kind",
        "price",
        "is_active",
        "on_hand",
        "reserved",
        "free",
    ]
    list_display_links = ["variety", "kind"]
    list_editable = ["price", "is_active"]
    list_filter = [LowStockFilter, "kind", "is_active"]
    list_select_related = ["variety"]
    search_fields = ["variety__name_uk", "variety__name_en", "variety__slug"]
    autocomplete_fields = ["variety"]
    fields = [
        "variety",
        "kind",
        "price",
        "is_active",
        "low_stock_threshold",
        "on_hand",
        "reserved",
        "free",
    ]
    readonly_fields = ["on_hand", "reserved", "free"]
    inlines = [MovementInline]
    actions_row = ["change_stock"]
    actions_detail = ["change_stock"]
    actions_list = ["export_stock", "import_stock"]

    def get_readonly_fields(self, request: HttpRequest, obj: Any = None) -> list[str]:
        readonly = list(super().get_readonly_fields(request, obj))
        # The variety and the type identify the product and its journal.
        return [*readonly, "variety", "kind"] if obj else readonly

    # unfold colours a (key, text) tuple only through a dict; with label=True the tuple
    # renders as two grey badges.
    @display(
        description=_("free"),
        ordering=F("on_hand") - F("reserved"),
        label={"danger": "danger", "warning": "warning", "success": "success"},
    )
    def free(self, product: Product) -> tuple[str, str]:
        text = f"{product.available} {product.get_unit_display()}"
        if product.available <= 0:
            return "danger", text
        if product.is_low:
            return "warning", text
        return "success", text

    # The views below need more than viewing: they change the stock.
    def has_stock_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return request.user.has_perm("inventory.add_stockmovement")

    @action(description=_("Change stock"), icon="inventory", permissions=["stock"])
    def change_stock(self, request: HttpRequest, object_id: int) -> HttpResponse:
        product = get_object_or_404(Product.objects.select_related("variety"), pk=object_id)
        form = StockChangeForm(request.POST or None)
        if request.method == "POST" and form.is_valid():
            data = form.cleaned_data
            operation = {
                "receipt": services.receive,
                "write_off": services.write_off,
                "count": services.count,
            }[data["operation"]]
            try:
                operation(product, data["quantity"], user=request.user, comment=data["comment"])
            except services.StockError as error:
                form.add_error("quantity", str(error))
            else:
                messages.success(request, gettext("The stock is updated."))
                return HttpResponseRedirect(
                    reverse("admin:inventory_product_change", args=[product.pk])
                )
        context = {
            **self.admin_site.each_context(request),
            "title": gettext("Change stock: %(product)s") % {"product": product},
            "opts": self.opts,
            "form": form,
            "product": product,
        }
        return render(request, "admin/inventory/stock_change.html", context)

    @action(description=_("Download the stock table"), icon="download", permissions=["view"])
    def export_stock(self, request: HttpRequest) -> HttpResponse:
        return download(stock_import.export_stock(), "stock.xlsx", XLSX.CONTENT_TYPE)

    @action(description=_("Upload the stock table"), icon="upload_file", permissions=["stock"])
    def import_stock(self, request: HttpRequest) -> HttpResponse:
        if not self.has_stock_permission(request):
            raise PermissionDenied
        form = StockImportForm(request.POST or None, request.FILES or None)
        report = None
        if request.method == "POST" and form.is_valid():
            check_only = form.cleaned_data["check_only"]
            report = stock_import.import_stock(form.cleaned_data["table"], check_only, request.user)
            self._report_import(request, report, check_only)
        context = {
            **self.admin_site.each_context(request),
            "title": gettext("Upload the stock table"),
            "opts": self.opts,
            "form": form,
            "report": report,
        }
        return render(request, "admin/inventory/stock_import.html", context)

    @staticmethod
    def _report_import(
        request: HttpRequest, report: stock_import.StockReport, check_only: bool
    ) -> None:
        if report.errors:
            messages.error(request, gettext("Nothing was changed: fix the errors and try again."))
            return
        rows = report.changed + report.received + report.counted
        if check_only:
            text = ngettext("%d change can be applied.", "%d changes can be applied.", rows)
            messages.info(request, text % rows)
        else:
            text = ngettext("%d change applied.", "%d changes applied.", rows)
            messages.success(request, text % rows)


@admin.register(StockMovement)
class StockMovementAdmin(BaseAdmin):
    """The journal: read-only, every change of a stock."""

    list_display = [
        "created_at",
        "product",
        "type",
        "on_hand_delta",
        "reserved_delta",
        "order",
        "user",
        "comment",
    ]
    list_filter = ["type", "product__kind", "created_at"]
    list_select_related = ["product__variety", "order", "user"]
    search_fields = ["product__variety__name_uk", "product__variety__slug", "order__number"]
    date_hierarchy = "created_at"

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False


@admin.register(SalesWindow)
class SalesWindowAdmin(TranslatedAdmin):
    list_display = ["kind", "opens_on", "closes_on", "banner"]
    list_filter = ["kind"]
    fields = ["kind", "opens_on", "closes_on", "banner"]


@admin.register(StockNotification)
class StockNotificationAdmin(BaseAdmin):
    """Who waits for a product; requests come from the site."""

    list_display = ["created_at", "product", "email", "language", "notified_at"]
    list_filter = ["notified_at", "product__kind", "language"]
    list_select_related = ["product__variety"]
    search_fields = ["email", "product__variety__name_uk"]
    readonly_fields = ["product", "email", "language", "created_at", "notified_at"]

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False
