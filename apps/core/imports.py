"""
Import and export of tables (CSV, XLSX) on top of django-import-export.

Rules shared by every import:
- rows are matched by `slug`; a row without a slug creates an object, an unknown slug is an error;
- an empty cell or a missing column leaves the field as it is, `-` clears it;
- the file is applied as a whole: any error in any row cancels everything;
- rows are written in batches with the same checks, slugs and history as `save()`.
"""

import csv
import re
from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import ForeignKey
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_str
from django.utils.translation import gettext as _
from django.utils.translation import ngettext
from import_export import resources, widgets
from import_export.admin import ImportExportMixin
from import_export.fields import Field
from import_export.formats import base_formats
from simple_history.utils import bulk_create_with_history, bulk_update_with_history
from unfold.contrib.import_export.forms import ExportForm, ImportForm

from apps.core import revalidation

CLEAR_MARK = "-"
MAX_ROWS = 5000
BATCH_SIZE = 500

TRUE_VALUES = {"так", "yes", "true", "1", "+", "є"}
FALSE_VALUES = {"ні", "no", "false", "0", "немає"}

# Spreadsheets run cells that start with these characters as formulas.
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
_NUMBER_RE = re.compile(r"[+-]?\d+([.,]\d+)?")


def is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def is_clear(value: Any) -> bool:
    return isinstance(value, str) and value.strip() == CLEAR_MARK


def escape_formula(value: Any) -> Any:
    """Prefix text a spreadsheet would run as a formula with an apostrophe; numbers stay."""
    if not isinstance(value, str) or not value.startswith(_FORMULA_START):
        return value
    return value if _NUMBER_RE.fullmatch(value) else f"'{value}"


def unescape_formula(value: Any) -> Any:
    """Undo `escape_formula`, so an exported file can be imported back."""
    if isinstance(value, str) and value.startswith("'") and value[1:].startswith(_FORMULA_START):
        return value[1:]
    return value


class TextWidget(widgets.Widget):
    def clean(self, value: Any, row: Any = None, **kwargs: Any) -> str:
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        return str(value).strip()

    def render(self, value: Any, obj: Any = None, **kwargs: Any) -> str:
        return "" if value is None else str(value)


class DecimalWidget(widgets.Widget):
    """Accepts `12,5`, `12.5`, `1 200`; rejects anything that is not a finite number."""

    def clean(self, value: Any, row: Any = None, **kwargs: Any) -> Decimal:
        text = re.sub(r"\s", "", str(value)).replace(",", ".")
        try:
            number = Decimal(text)
        except InvalidOperation:
            number = Decimal("NaN")
        if not number.is_finite():
            raise ValueError(_("“%(value)s” is not a number.") % {"value": value})
        return number

    def render(self, value: Any, obj: Any = None, **kwargs: Any) -> Any:
        return "" if value is None else value


class IntegerWidget(DecimalWidget):
    def clean(self, value: Any, row: Any = None, **kwargs: Any) -> int:  # type: ignore[override]
        number = super().clean(value)
        if number != number.to_integral_value():
            raise ValueError(_("“%(value)s” is not a whole number.") % {"value": value})
        return int(number)


class BooleanWidget(widgets.Widget):
    def clean(self, value: Any, row: Any = None, **kwargs: Any) -> bool:
        text = str(value).strip().casefold()
        if text in TRUE_VALUES:
            return True
        if text in FALSE_VALUES:
            return False
        raise ValueError(_("Write “так” or “ні” instead of “%(value)s”.") % {"value": value})

    def render(self, value: Any, obj: Any = None, **kwargs: Any) -> str:
        return "" if value is None else ("так" if value else "ні")


class DateWidget(widgets.Widget):
    def clean(self, value: Any, row: Any = None, **kwargs: Any) -> date:
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        for pattern in ("%Y-%m-%d", "%d.%m.%Y"):
            try:
                return datetime.strptime(str(value).strip(), pattern).date()
            except ValueError:
                continue
        raise ValueError(
            _("“%(value)s” is not a date; use 31.12.2026 or 2026-12-31.") % {"value": value}
        )

    def render(self, value: Any, obj: Any = None, **kwargs: Any) -> str:
        return value.isoformat() if value else ""


class SlugWidget(widgets.Widget):
    """A foreign key written as the slug of the related object."""

    def __init__(self, model: type) -> None:
        super().__init__()
        self.model = model
        # Filled once per import by `TableResource`.
        self.by_slug: dict[str, Any] = {}

    def load(self) -> None:
        self.by_slug = {obj.slug: obj for obj in self.model._default_manager.all()}

    def clean(self, value: Any, row: Any = None, **kwargs: Any) -> Any:
        slug = str(value).strip()
        if slug not in self.by_slug:
            raise ValueError(
                _("Unknown value “%(value)s”. Allowed: %(allowed)s.")
                % {"value": slug, "allowed": ", ".join(self.by_slug)}
            )
        return self.by_slug[slug]

    def render(self, value: Any, obj: Any = None, **kwargs: Any) -> str:
        return value.slug if value else ""


WIDGETS: dict[str, type[widgets.Widget]] = {
    "DecimalField": DecimalWidget,
    "SmallIntegerField": IntegerWidget,
    "BooleanField": BooleanWidget,
    "DateField": DateWidget,
}


class TableResource(resources.ModelResource):
    """Base of the importable tables; see the module docstring for the rules."""

    # Whether rows without a slug create objects.
    allow_create = True
    # Columns that are exported for reference and ignored by the import.
    readonly_columns: tuple[str, ...] = ()
    # Pages of the site to refresh after the import.
    revalidate_tag = ""
    # What an update writes besides the imported columns.
    derived_fields: tuple[str, ...] = ()

    class Meta:
        use_bulk = True
        batch_size = BATCH_SIZE
        skip_unchanged = True
        report_skipped = False
        import_id_fields = ("slug",)

    @classmethod
    def field_from_django_field(
        cls, field_name: str, django_field: Any, readonly: bool = False
    ) -> Field:
        if isinstance(django_field, ForeignKey):
            widget: widgets.Widget = SlugWidget(django_field.remote_field.model)
        else:
            widget = WIDGETS.get(cls._kind(django_field), TextWidget)()
        return Field(
            attribute=field_name,
            column_name=field_name,
            widget=widget,
            readonly=readonly or field_name in cls.readonly_columns,
        )

    @staticmethod
    def _kind(django_field: Any) -> str:
        return next(
            (
                klass.__name__
                for klass in type(django_field).__mro__
                if klass.__name__ in WIDGETS and klass.__name__ != "Field"
            ),
            "",
        )

    # Import

    def before_import(self, dataset: Any, **kwargs: Any) -> None:
        self._normalize(dataset)
        for field in self.fields.values():
            if isinstance(field.widget, SlugWidget):
                field.widget.load()
        # Rows stay locked until the import ends (the preview rolls back right away).
        rows = self.get_queryset().select_for_update(of=("self",))
        self._existing = {obj.slug: obj for obj in rows}
        self._taken = set(self._existing)
        self._seen: set[str] = set()
        self._columns = [name for name in dataset.headers if name in self.fields]

    def _normalize(self, dataset: Any) -> None:
        """Trim the headers, drop empty columns and rows, and check the size and the columns."""
        headers = [force_str(name or "").strip() for name in dataset.headers or []]
        keep = [index for index, name in enumerate(headers) if name]
        names = [headers[index] for index in keep]
        rows = [
            tuple(unescape_formula(row[index]) for index in keep)
            for row in dataset
            if not all(is_blank(value) for value in row)
        ]
        duplicates = sorted({name for name in names if names.count(name) > 1})
        if duplicates:
            raise ValueError(_("Repeated columns: %(names)s.") % {"names": ", ".join(duplicates)})
        unknown = [name for name in names if name not in self.fields]
        if unknown:
            raise ValueError(_("Unknown columns: %(names)s.") % {"names": ", ".join(unknown)})
        if "slug" not in names:
            raise ValueError(_("The file must have the column “slug”."))
        if len(rows) > MAX_ROWS:
            raise ValueError(
                ngettext(
                    "The file may have at most %(count)d row.",
                    "The file may have at most %(count)d rows.",
                    MAX_ROWS,
                )
                % {"count": MAX_ROWS}
            )
        dataset.wipe()
        dataset.headers = names
        for row in rows:
            dataset.append(row)

    def get_instance(self, instance_loader: Any, row: Any) -> Any:
        slug = row.get("slug")
        if is_blank(slug):
            if not self.allow_create:
                raise ValidationError({"slug": _("The slug is required.")})
            return None
        slug = str(slug).strip()
        if slug not in self._existing:
            raise ValidationError(
                {
                    "slug": _("There is no “%(slug)s”. Leave the slug empty to add a new object.")
                    % {"slug": slug}
                }
            )
        if slug in self._seen:
            raise ValidationError(
                {"slug": _("The slug “%(slug)s” is repeated in the file.") % {"slug": slug}}
            )
        self._seen.add(slug)
        return self._existing[slug]

    def import_field(
        self, field: Field, instance: Any, row: Any, is_m2m: bool = False, **kwargs: Any
    ) -> None:
        value = row.get(field.column_name)
        if field.readonly or field.attribute == "slug" or is_blank(value):
            return
        if is_clear(value):
            django_field = self._meta.model._meta.get_field(field.attribute)
            setattr(instance, field.attribute, None if django_field.null else "")
            return
        super().import_field(field, instance, row, is_m2m, **kwargs)

    def skip_row(
        self, instance: Any, original: Any, row: Any, import_validation_errors: Any = None
    ) -> bool:
        # A new object is never "unchanged", even when it only has default values.
        if original.pk is None:
            return False
        return super().skip_row(instance, original, row, import_validation_errors)

    def validate_instance(
        self, instance: Any, import_validation_errors: Any = None, validate_unique: bool = True
    ) -> None:
        """
        Run the model validation without a query per row.

        The slug is the only unique field and is never imported; range constraints are checked
        by `clean()`. Cleaning also sanitizes rich text.
        """
        errors = dict(import_validation_errors or {})
        try:
            instance.full_clean(
                exclude={"slug", *errors}, validate_unique=False, validate_constraints=False
            )
        except ValidationError as error:
            errors = error.update_error_dict(errors)
        if errors:
            raise ValidationError(errors)

    def before_save_instance(self, instance: Any, row: Any, **kwargs: Any) -> None:
        if not instance.slug:
            instance.slug = instance.generate_slug(taken=self._taken)
            self._taken.add(instance.slug)
        instance.updated_at = timezone.now()

    def get_bulk_update_fields(self) -> list[str]:
        imported = [name for name in self._columns if name not in ("slug", *self.readonly_columns)]
        return [*imported, *self.derived_fields, "updated_at"]

    def bulk_create(
        self,
        using_transactions: bool,
        dry_run: bool,
        raise_errors: bool,
        batch_size: int | None = None,
        result: Any = None,
    ) -> None:
        self._write(
            self.create_instances, self._create_batch, raise_errors=raise_errors, result=result
        )

    def bulk_update(
        self,
        using_transactions: bool,
        dry_run: bool,
        raise_errors: bool,
        batch_size: int | None = None,
        result: Any = None,
    ) -> None:
        self._write(
            self.update_instances, self._update_batch, raise_errors=raise_errors, result=result
        )

    def _write(self, instances: list, write: Any, raise_errors: bool, result: Any) -> None:
        if not instances:
            return
        try:
            write(instances)
            # Bulk writes send no signals; a rolled back preview drops this call.
            if self.revalidate_tag:
                revalidation.revalidate(self.revalidate_tag)
        except Exception as error:
            self.handle_import_error(result, error, raise_errors)
        finally:
            instances.clear()

    def _create_batch(self, instances: list) -> None:
        model = self._meta.model
        if hasattr(model, "history"):
            bulk_create_with_history(list(instances), model, batch_size=BATCH_SIZE)
        else:
            model._default_manager.bulk_create(list(instances), batch_size=BATCH_SIZE)

    def _update_batch(self, instances: list) -> None:
        model = self._meta.model
        fields = self.get_bulk_update_fields()
        if hasattr(model, "history"):
            bulk_update_with_history(list(instances), model, fields, batch_size=BATCH_SIZE)
        else:
            model._default_manager.bulk_update(list(instances), fields, batch_size=BATCH_SIZE)

    # Export

    def export_resource(self, instance: Any, selected_fields: Any = None, **kwargs: Any) -> list:
        return [
            escape_formula(value)
            for value in super().export_resource(instance, selected_fields, **kwargs)
        ]


class CSV(base_formats.CSV):
    """CSV as Excel reads and writes it: UTF-8 with BOM, `;` or `,` between the cells."""

    def create_dataset(self, in_stream: Any, **kwargs: Any) -> Any:
        header = in_stream.lstrip("﻿").split("\n", 1)[0]
        delimiter = max(";,\t", key=header.count)
        # Cells may hold long descriptions (the default limit is 128 KB).
        csv.field_size_limit(10 * 1024 * 1024)
        return super().create_dataset(in_stream.lstrip("﻿"), delimiter=delimiter, **kwargs)

    def export_data(self, dataset: Any, **kwargs: Any) -> str:
        return super().export_data(dataset, delimiter=";", **kwargs)


class XLSX(base_formats.XLSX):
    """The first sheet with data; formulas were replaced with their values by Excel."""


FORMATS: list[type[base_formats.Format]] = [XLSX, CSV]


class TableExportMixin:
    """Export of a list to CSV and XLSX; needs the permission to view the model."""

    export_form_class = ExportForm
    to_encoding = "utf-8-sig"
    formats = FORMATS
    export_formats = FORMATS
    import_formats = FORMATS

    def has_export_permission(self, request: HttpRequest) -> bool:
        return self.has_view_permission(request)  # type: ignore[attr-defined]


class TableImportMixin(TableExportMixin, ImportExportMixin):
    """Import and export of a list in the admin."""

    import_form_class = ImportForm

    def has_import_permission(self, request: HttpRequest) -> bool:
        return self.has_change_permission(request) and bool(
            self.get_import_resource_classes(request)
        )

    def get_import_resource_classes(self, request: HttpRequest) -> Iterable[type[TableResource]]:
        """Tables the user may import: creating objects needs the "add" permission."""
        allowed = super().get_import_resource_classes(request)
        if self.has_add_permission(request):  # type: ignore[attr-defined]
            return allowed
        return [resource for resource in allowed if not resource.allow_create]

    def choose_import_resource_class(self, form: Any, request: HttpRequest) -> Any:
        # The index comes from a hidden field of the confirmation form.
        allowed = list(self.get_import_resource_classes(request))
        index = self.get_resource_index(form)
        if not 0 <= index < len(allowed):
            raise PermissionDenied
        return allowed[index]

    def get_import_data_kwargs(self, **kwargs: Any) -> dict[str, Any]:
        return {
            **super().get_import_data_kwargs(**kwargs),
            "use_transactions": True,
            "rollback_on_validation_errors": True,
        }

    def process_result(self, result: Any, request: HttpRequest) -> HttpResponse:
        """The data may have changed since the preview: never report a failed import as done."""
        if result.has_errors() or result.has_validation_errors():
            messages.error(
                request,
                _("Nothing was imported: the data changed after the preview. Try again."),
            )
            return HttpResponseRedirect(
                reverse("admin:{}_{}_import".format(*self.get_model_info()))
            )
        return super().process_result(result, request)
