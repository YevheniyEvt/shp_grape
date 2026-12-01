"""Importable and exportable tables of the catalog, and the Excel template for the owner."""

import io
from typing import Any

from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from apps.catalog.models import VARIETY_RANGES, Variety
from apps.catalog.selectors import DICTIONARY_MODELS
from apps.core.imports import TableResource
from apps.core.revalidation import CATALOG

PRICE_COLUMNS = ("cutting_price", "cutting_available", "sapling_price", "sapling_available")
# Rows of the template that get drop-down lists.
TEMPLATE_ROWS = 1000

FIRST_LETTERS = ("first_letter_uk", "first_letter_en")


class VarietyResource(TableResource):
    """Every field of a variety."""

    derived_fields = FIRST_LETTERS
    revalidate_tag = CATALOG

    class Meta(TableResource.Meta):
        model = Variety
        name = gettext_lazy("Varieties: all fields")
        fields = (
            "slug",
            "name_uk",
            "name_en",
            "alt_names_uk",
            "alt_names_en",
            "author_uk",
            "author_en",
            *DICTIONARY_MODELS,
            *(f"{name}_{bound}" for name in VARIETY_RANGES for bound in ("min", "max")),
            "frost_resistance",
            *PRICE_COLUMNS,
            "is_featured",
            "is_published",
            "description_uk",
            "description_en",
        )

    def get_queryset(self) -> Any:
        return super().get_queryset().select_related(*DICTIONARY_MODELS)

    def filter_export(self, queryset: Any, **kwargs: Any) -> Any:
        return queryset.select_related(*DICTIONARY_MODELS)

    def before_save_instance(self, instance: Variety, row: Any, **kwargs: Any) -> None:
        super().before_save_instance(instance, row, **kwargs)
        instance.update_first_letters()


class PriceResource(TableResource):
    """
    Prices and availability of existing varieties.

    Separate from the characteristics: stage 10 moves prices to products.
    """

    allow_create = False
    readonly_columns = ("name_uk",)
    revalidate_tag = CATALOG

    class Meta(TableResource.Meta):
        model = Variety
        name = gettext_lazy("Prices and availability")
        fields = ("slug", "name_uk", *PRICE_COLUMNS)


def import_template() -> bytes:
    """
    An empty XLSX table of varieties for the owner.

    Cells of reference lists and yes/no columns offer their values in a drop-down list; the
    second sheet explains the slugs.
    """
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = _("Varieties")
    columns = list(VarietyResource.Meta.fields)
    sheet.append(columns)
    sheet.freeze_panes = "C2"
    lists = workbook.create_sheet(_("Reference lists"))

    list_column = 1
    for index, name in enumerate(columns, start=1):
        letter = get_column_letter(index)
        sheet[f"{letter}1"].font = Font(bold=True)
        sheet.column_dimensions[letter].width = max(12, len(name) + 2)
        if name in DICTIONARY_MODELS:
            rows = list(DICTIONARY_MODELS[name].objects.all())
            lists.cell(1, list_column, name).font = Font(bold=True)
            for row, obj in enumerate(rows, start=2):
                lists.cell(row, list_column, obj.slug)
                lists.cell(row, list_column + 1, obj.name)
            source = get_column_letter(list_column)
            formula = f"'{lists.title}'!${source}$2:${source}${max(len(rows) + 1, 2)}"
            list_column += 3
        elif Variety._meta.get_field(name).get_internal_type() == "BooleanField":
            formula = '"так,ні"'
        else:
            continue
        validation = DataValidation(type="list", formula1=formula, allow_blank=True)
        # A dash clears a reference: an unlisted value is a hint, the import checks it anyway.
        validation.showErrorMessage = False
        sheet.add_data_validation(validation)
        validation.add(f"{letter}2:{letter}{TEMPLATE_ROWS}")
    for column in range(1, list_column):
        lists.column_dimensions[get_column_letter(column)].width = 22

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
