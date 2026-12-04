"""
Import of products and stock from a table (XLSX or CSV): prices, receipts and stocktaking.

Columns:
- `slug` (variety) and `kind` (`cutting`, `sapling`, `grapes` or the Ukrainian name) find the
  product; a missing product is created when the row has a price;
- `price`, `is_active` change the product; an empty cell leaves the value as it is;
- `receive` adds goods that arrived, `count` sets the counted stock (one of them per row);
- `name_uk`, `on_hand`, `reserved`, `available` are exported for reference and ignored.

The file is applied as a whole: any error in any row cancels everything. A check runs the same
code and rolls back.
"""

import io
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext as _
from django.utils.translation import override
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from apps.catalog.models import Variety
from apps.core.imports import (
    CSV,
    XLSX,
    BooleanWidget,
    DecimalWidget,
    IntegerWidget,
    escape_formula,
    is_blank,
    unescape_formula,
)
from apps.inventory import services
from apps.inventory.models import Product, ProductKind
from apps.inventory.selectors import kind_ordering

REQUIRED = ("slug", "kind")
EDITABLE = ("price", "is_active", "receive", "count")
REFERENCE = ("name_uk", "on_hand", "reserved", "available")
COLUMNS = (*REQUIRED, *REFERENCE[:1], *EDITABLE[:2], *REFERENCE[1:], *EDITABLE[2:])
MAX_ROWS = 5000


class ImportCancelled(Exception):
    """Rolls back a check or a file with errors."""


@dataclass
class StockReport:
    created: int = 0
    updated: int = 0
    received: int = 0
    counted: int = 0
    errors: list[tuple[int, str]] = field(default_factory=list)

    @property
    def changed(self) -> int:
        return self.created + self.updated


def _kinds() -> dict[str, str]:
    """Kind values and their Ukrainian names, case-insensitive."""
    with override("uk"):
        names = {str(label).casefold(): value for value, label in ProductKind.choices}
    return names | {value: value for value in ProductKind.values}


def read_rows(uploaded: Any) -> list[dict[str, Any]]:
    """Rows of an uploaded XLSX or CSV file as dicts of trimmed headers; empty rows dropped."""
    name = uploaded.name.lower()
    content = uploaded.read()
    if name.endswith(".xlsx"):
        dataset = XLSX().create_dataset(content)
    elif name.endswith(".csv"):
        dataset = CSV().create_dataset(content.decode("utf-8-sig"))
    else:
        raise ValueError(_("Upload an XLSX or CSV file."))
    headers = [str(header or "").strip() for header in dataset.headers or []]
    unknown = [h for h in headers if h and h not in (*REQUIRED, *EDITABLE, *REFERENCE)]
    if unknown:
        raise ValueError(_("Unknown columns: %(names)s.") % {"names": ", ".join(unknown)})
    missing = [name for name in REQUIRED if name not in headers]
    if missing:
        raise ValueError(
            _("The file must have the columns: %(names)s.") % {"names": ", ".join(missing)}
        )
    rows = [
        {
            header: unescape_formula(value)
            for header, value in zip(headers, row, strict=False)
            if header
        }
        for row in dataset
        if not all(is_blank(value) for value in row)
    ]
    if len(rows) > MAX_ROWS:
        raise ValueError(_("The file may have at most %(count)d rows.") % {"count": MAX_ROWS})
    return rows


def _value(row: dict[str, Any], name: str, widget: Any) -> Any:
    value = row.get(name)
    return None if is_blank(value) else widget.clean(value)


def _apply_row(row: dict[str, Any], varieties: dict, kinds: dict, seen: set, report, user) -> None:
    slug = str(row.get("slug") or "").strip()
    variety = varieties.get(slug)
    if variety is None:
        raise ValueError(_("There is no variety “%(slug)s”.") % {"slug": slug})
    kind = kinds.get(str(row.get("kind") or "").strip().casefold())
    if kind is None:
        raise ValueError(
            _("Unknown type “%(value)s”. Allowed: %(allowed)s.")
            % {"value": row.get("kind"), "allowed": ", ".join(ProductKind.values)}
        )
    if (slug, kind) in seen:
        raise ValueError(_("The product is repeated in the file."))
    seen.add((slug, kind))

    price: Decimal | None = _value(row, "price", DecimalWidget())
    is_active: bool | None = _value(row, "is_active", BooleanWidget())
    receive: int | None = _value(row, "receive", IntegerWidget())
    counted: int | None = _value(row, "count", IntegerWidget())
    if receive is not None and counted is not None:
        raise ValueError(_("Fill either “receive” or “count”, not both."))
    if receive is not None and receive <= 0:
        raise ValueError(_("“receive” must be positive."))
    if counted is not None and counted < 0:
        raise ValueError(_("“count” cannot be negative."))

    product = Product.objects.filter(variety=variety, kind=kind).first()
    if product is None:
        if price is None:
            raise ValueError(_("A new product needs a price."))
        product = Product(variety=variety, kind=kind, price=price)
        report.created += 1
    elif (price is not None and price != product.price) or (
        is_active is not None and is_active != product.is_active
    ):
        report.updated += 1
    if price is not None:
        product.price = price
    if is_active is not None:
        product.is_active = is_active
    product.full_clean(exclude=["variety"], validate_unique=False, validate_constraints=False)
    product.save()

    comment = _("Import from a file")
    if receive is not None:
        services.receive(product, receive, user=user, comment=comment)
        report.received += 1
    if counted is not None:
        services.count(product, counted, user=user, comment=comment)
        report.counted += 1


def import_stock(uploaded: Any, check_only: bool, user=None) -> StockReport:
    """Apply a file of products and stock; see the module docstring."""
    report = StockReport()
    try:
        rows = read_rows(uploaded)
    except ValueError as error:
        report.errors.append((0, str(error)))
        return report
    kinds = _kinds()
    varieties = {
        v.slug: v
        for v in Variety.objects.filter(slug__in={str(r.get("slug") or "").strip() for r in rows})
    }
    seen: set[tuple[str, str]] = set()
    try:
        with transaction.atomic():
            for line, row in enumerate(rows, start=2):
                try:
                    _apply_row(row, varieties, kinds, seen, report, user)
                except (ValueError, ValidationError, services.StockError) as error:
                    message = (
                        "; ".join(error.messages)
                        if isinstance(error, ValidationError)
                        else str(error)
                    )
                    report.errors.append((line, message))
            if report.errors or check_only:
                raise ImportCancelled
    except ImportCancelled:
        pass
    return report


def export_stock() -> bytes:
    """All products as an XLSX table in the import format; fill `receive` or `count`, upload."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = _("Stock")
    sheet.append(list(COLUMNS))
    products = Product.objects.select_related("variety").order_by(
        "variety__name_uk", "variety_id", kind_ordering()
    )
    for product in products:
        sheet.append(
            [
                escape_formula(value)
                for value in (
                    product.variety.slug,
                    product.kind,
                    product.variety.name_uk,
                    product.price,
                    "так" if product.is_active else "ні",
                    product.on_hand,
                    product.reserved,
                    product.available,
                    None,
                    None,
                )
            ]
        )
    for index, name in enumerate(COLUMNS, start=1):
        letter = get_column_letter(index)
        sheet[f"{letter}1"].font = Font(bold=True)
        sheet.column_dimensions[letter].width = 30 if name == "name_uk" else 12
    sheet.freeze_panes = "D2"
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
