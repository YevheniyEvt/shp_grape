"""Printable documents of orders: invoices and the picking list."""

from collections.abc import Sequence
from decimal import Decimal

from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext as _

from apps.core.formats import money
from apps.core.pdf import Document
from apps.inventory.models import ProductKind
from apps.orders.models import Order
from apps.orders.selectors import picking_list


def _invoice(pdf: Document, order: Order) -> None:
    pdf.add_page()
    pdf.title_line(str(order))
    date = date_format(timezone.localtime(order.created_at), "SHORT_DATE_FORMAT")
    details = [
        (_("Date"), date),
        (_("Customer"), order.full_name),
        (_("Phone"), order.phone),
        (_("City"), order.city),
        (_("Nova Poshta office"), order.delivery_office),
        (_("Comment"), order.comment),
    ]
    for label, value in details:
        if value:
            pdf.line_text(f"{label}: {value}")
    rows = []
    total = Decimal(0)
    for number, item in enumerate(order.items.all(), start=1):
        total += item.line_total
        rows.append(
            [
                number,
                item.variety_name,
                item.get_kind_display(),
                item.quantity,
                money(item.unit_price),
                money(item.line_total),
            ]
        )
    pdf.grid(
        ["№", _("Variety"), _("Type"), _("Qty"), _("Price, UAH"), _("Sum, UAH")],
        rows,
        widths=[8, 70, 28, 18, 32, 32],
        aligns=["RIGHT", "LEFT", "LEFT", "RIGHT", "RIGHT", "RIGHT"],
    )
    pdf.title_line(_("Total: %(sum)s UAH") % {"sum": money(total)}, size=12)


def invoices_pdf(orders: Sequence[Order]) -> bytes:
    """An invoice per page (items prefetched)."""
    pdf = Document()
    for order in orders:
        _invoice(pdf, order)
    return pdf.to_bytes()


def picking_list_pdf(orders: Sequence[Order]) -> bytes:
    """What to prepare for all the orders together."""
    pdf = Document()
    pdf.add_page()
    pdf.title_line(_("Picking list"))
    pdf.line_text(_("Orders: %(numbers)s") % {"numbers": ", ".join(o.number for o in orders)})
    kinds = dict(ProductKind.choices)
    pdf.grid(
        [_("Variety"), _("Type"), _("Qty"), "✓"],
        [[line.name, kinds[line.kind], line.quantity, ""] for line in picking_list(orders)],
        widths=[100, 40, 25, 15],
        aligns=["LEFT", "LEFT", "RIGHT", "CENTER"],
    )
    return pdf.to_bytes()
