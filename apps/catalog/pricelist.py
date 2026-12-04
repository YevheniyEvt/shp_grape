"""The price list generated from the catalog: PDF and XLSX."""

import io
from decimal import Decimal

from django.db.models import QuerySet
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext as _
from openpyxl import Workbook
from openpyxl.styles import Font

from apps.catalog.models import Variety
from apps.catalog.selectors import localized, published_varieties
from apps.core.formats import money
from apps.core.imports import escape_formula
from apps.core.pdf import Document
from apps.inventory.selectors import KIND_ORDER, active_products_prefetch, in_stock_exists


def price_list_varieties() -> QuerySet[Variety]:
    """Published varieties with a product on sale that has free stock."""
    return (
        published_varieties()
        .filter(in_stock_exists())
        .select_related("ripening", "berry_color")
        .prefetch_related(active_products_prefetch())
        .order_by(localized("name"), "pk")
    )


def _prices(variety: Variety) -> list[Decimal | None]:
    """The price of each kind (cutting, sapling, grapes per kg), or None when it is not in stock."""
    by_kind = {p.kind: p.price for p in variety.active_products if p.available > 0}
    return [by_kind.get(kind) for kind in KIND_ORDER]


def price_list_rows() -> list[tuple]:
    return [
        (
            variety.name,
            variety.ripening.name if variety.ripening else "",
            variety.berry_color.name if variety.berry_color else "",
            *_prices(variety),
        )
        for variety in price_list_varieties()
    ]


def _headers() -> list[str]:
    return [
        _("Variety"),
        _("Ripening"),
        _("Berry colour"),
        _("Cutting, UAH"),
        _("Sapling, UAH"),
        _("Grapes, UAH/kg"),
    ]


def _title() -> str:
    today = date_format(timezone.localdate(), "SHORT_DATE_FORMAT")
    return _("Price list, %(date)s") % {"date": today}


def price_list_pdf() -> bytes:
    pdf = Document()
    pdf.add_page()
    pdf.title_line(_title())
    pdf.grid(
        _headers(),
        [
            [name, ripening, color, *(money(price) if price else "—" for price in prices)]
            for name, ripening, color, *prices in price_list_rows()
        ],
        widths=[55, 34, 30, 23, 23, 25],
        aligns=["LEFT", "LEFT", "LEFT", "RIGHT", "RIGHT", "RIGHT"],
    )
    return pdf.to_bytes()


def price_list_xlsx() -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = _("Price list")
    sheet.append(_headers())
    for row in price_list_rows():
        sheet.append([escape_formula(value) for value in row])
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for letter, width in zip("ABCDEF", (36, 20, 16, 14, 14, 16), strict=True):
        sheet.column_dimensions[letter].width = width
    sheet.freeze_panes = "A2"
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
