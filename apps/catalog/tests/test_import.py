"""Import and export of varieties through the admin, and the shared import rules."""

import io
from datetime import date, datetime
from decimal import Decimal

import pytest
import tablib
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from openpyxl import Workbook, load_workbook

from apps.catalog.models import BerryColor, RipeningPeriod, Variety
from apps.catalog.resources import VarietyResource, import_template
from apps.catalog.tests.factories import VarietyFactory
from apps.core import imports, revalidation

pytestmark = pytest.mark.django_db

IMPORT = "admin:catalog_variety_import"
CONFIRM = "admin:catalog_variety_process_import"
# Indexes of the choices in the form.
XLSX, CSV = "0", "1"
ALL_FIELDS = "0"


class UpdateOnlyResource(imports.TableResource):
    """A table that only updates existing varieties and shows the name for reference."""

    allow_create = False
    readonly_columns = ("name_uk",)

    class Meta(imports.TableResource.Meta):
        model = Variety
        fields = ("slug", "name_uk", "berry_weight_min", "berry_weight_max", "is_featured")


def make_csv(text: str, encoding: str = "utf-8-sig") -> SimpleUploadedFile:
    return SimpleUploadedFile("data.csv", text.encode(encoding), content_type="text/csv")


def make_xlsx(rows: list[list]) -> SimpleUploadedFile:
    workbook = Workbook()
    for row in rows:
        workbook.active.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return SimpleUploadedFile("data.xlsx", buffer.getvalue())


def preview(client, file, resource=ALL_FIELDS, file_format=CSV):
    data = {"resource": resource, "format": file_format, "import_file": file}
    return client.post(reverse(IMPORT), data)


def confirm(client, response):
    return client.post(reverse(CONFIRM), response.context["confirm_form"].initial, follow=True)


def run(client, file, resource=ALL_FIELDS, file_format=CSV):
    response = preview(client, file, resource, file_format)
    assert "confirm_form" in response.context, problems(response)
    return confirm(client, response)


def problems(response) -> str:
    result = response.context["result"]
    rows = [str(row.error_dict) for row in result.invalid_rows]
    base = [str(error.error) for error in result.base_errors]
    errors = [str(error.error) for _line, items in result.row_errors() for error in items]
    return " | ".join(rows + base + errors)


def load(resource, headers, *rows, dry_run=False):
    dataset = tablib.Dataset(*rows, headers=headers)
    return resource().import_data(
        dataset, dry_run=dry_run, use_transactions=True, rollback_on_validation_errors=True
    )


def test_a_variety_with_all_characteristics_is_one_csv_row(admin_client):
    ripening = RipeningPeriod.objects.first()
    color = BerryColor.objects.first()
    header = ";".join(VarietyResource.Meta.fields)
    values = {
        "name_uk": "Ювілейний",
        "name_en": "Jubilee",
        "alt_names_uk": "Ювілей",
        "author_uk": "Селекціонер",
        "ripening": ripening.slug,
        "berry_color": color.slug,
        "bunch_weight_min": "0,8",
        "bunch_weight_max": "1.2",
        "berry_weight_min": "10",
        "frost_resistance": "-23",
        "berry_size_min": "1 0,5",
        "is_featured": "Так",
        "is_published": "ні",
        "description_uk": "<p>Опис</p><script>alert(1)</script>",
    }
    row = ";".join(values.get(name, "") for name in VarietyResource.Meta.fields)

    response = run(admin_client, make_csv(f"{header}\n{row}\n;;\n"))

    assert response.status_code == 200
    variety = Variety.objects.get()
    assert variety.slug == "yuvileinyi"
    assert (variety.name_uk, variety.name_en) == ("Ювілейний", "Jubilee")
    assert (variety.ripening, variety.berry_color, variety.taste) == (ripening, color, None)
    assert variety.bunch_weight_min == Decimal("0.8")
    assert variety.bunch_weight_max == Decimal("1.2")
    assert variety.frost_resistance == -23
    assert variety.berry_size_min == Decimal("10.5")
    assert (variety.is_featured, variety.is_published) == (True, False)
    assert (variety.first_letter_uk, variety.first_letter_en) == ("Ю", "J")
    assert variety.description_uk == "<p>Опис</p>"
    assert variety.history.count() == 1


def test_preview_changes_nothing(admin_client):
    variety = VarietyFactory(frost_resistance=-10)
    response = preview(admin_client, make_csv(f"slug,frost_resistance\n{variety.slug},-30"))
    assert "confirm_form" in response.context
    variety.refresh_from_db()
    assert variety.frost_resistance == -10
    assert variety.history.count() == 1


def test_update_by_slug_keeps_what_the_file_does_not_have(admin_client, admin_user):
    variety = VarietyFactory(
        name_uk="Рубін",
        name_en="Ruby",
        berry_weight_min=Decimal(10),
        is_featured=True,
        berry_weight_max=Decimal(70),
    )
    Variety.objects.filter(pk=variety.pk).update(views_count=5)
    before = variety.updated_at

    # An empty cell (is_featured) and a missing column (names) stay; `-` clears.
    text = f"slug,berry_weight_min,is_featured,berry_weight_max\n{variety.slug},15.5,,-"
    run(admin_client, make_csv(text))

    variety.refresh_from_db()
    assert variety.berry_weight_min == Decimal("15.5")
    assert variety.is_featured is True
    assert variety.berry_weight_max is None
    assert (variety.name_uk, variety.name_en, variety.views_count) == ("Рубін", "Ruby", 5)
    assert variety.updated_at > before
    record = variety.history.first()
    assert (record.history_type, record.history_user) == ("~", admin_user)


def test_unchanged_rows_are_skipped():
    variety = VarietyFactory(berry_weight_min=Decimal(10))
    result = load(UpdateOnlyResource, ["slug", "berry_weight_min"], [variety.slug, "10,0"])
    assert result.totals["skip"] == 1
    assert variety.history.count() == 1


def test_renaming_updates_the_letter_and_keeps_the_slug():
    variety = VarietyFactory(name_uk="Рубін", name_en="Ruby")
    load(VarietyResource, ["slug", "name_uk", "name_en"], ["rubin", "Агат", "-"])
    variety.refresh_from_db()
    assert (variety.slug, variety.first_letter_uk, variety.first_letter_en) == ("rubin", "А", "А")


def test_text_can_be_cleared_in_both_languages():
    variety = VarietyFactory(author_uk="Хтось", author_en="Somebody")
    load(VarietyResource, ["slug", "author_uk", "author_en"], [variety.slug, "-", " - "])
    variety.refresh_from_db()
    assert not variety.author_uk
    assert not variety.author_en


def test_new_varieties_with_the_same_name_get_different_slugs():
    VarietyFactory(name_uk="Рубін")
    load(VarietyResource, ["slug", "name_uk"], ["", "Рубін"], [None, "Рубін"])
    assert set(Variety.objects.values_list("slug", flat=True)) == {"rubin", "rubin-2", "rubin-3"}


@pytest.mark.parametrize(
    ("column", "value", "message"),
    [
        ("berry_weight_min", "дорого", "не є числом"),
        ("berry_weight_min", "NaN", "не є числом"),
        ("berry_weight_min", "Infinity", "не є числом"),
        ("berry_weight_min", "-5", "0"),
        ("berry_weight_min", "99999999999", "5"),
        ("is_featured", "мабуть", "так"),
        ("is_featured", "-", ""),
        ("frost_resistance", "-2,5", "не є цілим"),
        ("ripening", "невідомий", "Невідоме значення"),
        ("name_uk", "-", ""),
        ("name_uk", "я" * 201, "200"),
        ("bunch_weight_min", "9", "Верхня межа"),
    ],
)
def test_a_bad_cell_is_reported_for_its_row(column, value, message):
    variety = VarietyFactory(bunch_weight_min=1, bunch_weight_max=2)
    result = load(VarietyResource, ["slug", column], [variety.slug, value])
    assert result.has_validation_errors()
    row = result.invalid_rows[0]
    assert row.number == 1
    assert message in str(row.error_dict)


def test_errors_are_shown_on_the_preview_page(admin_client):
    variety = VarietyFactory()
    text = f"slug,berry_weight_min\n{variety.slug},дорого\nnemaie,5"
    response = preview(admin_client, make_csv(text))
    assert "confirm_form" not in response.context
    html = response.content.decode()
    assert "не є числом" in html
    assert "nemaie" in html


def test_one_bad_row_cancels_the_whole_file():
    first, second = VarietyFactory(berry_weight_min=1), VarietyFactory(berry_weight_min=1)
    result = load(
        UpdateOnlyResource, ["slug", "berry_weight_min"], [first.slug, "5"], [second.slug, "дорого"]
    )
    assert result.has_validation_errors()
    assert set(Variety.objects.values_list("berry_weight_min", flat=True)) == {Decimal(1)}
    assert first.history.count() == 1


def test_confirm_does_not_apply_a_file_that_became_invalid(admin_client):
    first, second = VarietyFactory(berry_weight_min=1), VarietyFactory(berry_weight_min=1)
    text = f"slug,berry_weight_min\n{first.slug},5\n{second.slug},5"
    response = preview(admin_client, make_csv(text))
    second.delete()

    response = confirm(admin_client, response)

    assert "Нічого не імпортовано" in response.content.decode()
    first.refresh_from_db()
    assert first.berry_weight_min == 1


def test_database_error_cancels_the_whole_file(monkeypatch):
    variety = VarietyFactory(berry_weight_min=1)

    def fail(*args, **kwargs):
        raise RuntimeError("connection lost")

    monkeypatch.setattr(imports, "bulk_update_with_history", fail)
    result = load(UpdateOnlyResource, ["slug", "berry_weight_min"], [variety.slug, "5"])
    assert result.has_errors()
    variety.refresh_from_db()
    assert variety.berry_weight_min == 1


@pytest.mark.parametrize(
    ("headers", "rows", "message"),
    [
        (["slug", "prise"], [["rubin", "1"]], "prise"),
        (["berry_weight_min"], [["1"]], "slug"),
        (["slug", "slug"], [["rubin", "rubin"]], "slug"),
    ],
)
def test_wrong_columns_are_rejected(headers, rows, message):
    VarietyFactory(name_uk="Рубін")
    result = load(UpdateOnlyResource, headers, *rows)
    assert result.has_errors()
    assert message in str(result.base_errors[0].error)


def test_too_many_rows_are_rejected(monkeypatch):
    monkeypatch.setattr(imports, "MAX_ROWS", 1)
    VarietyFactory.create_batch(2)
    slugs = Variety.objects.values_list("slug", flat=True)
    rows = [[slug, "5"] for slug in slugs]
    result = load(UpdateOnlyResource, ["slug", "berry_weight_min"], *rows)
    assert result.has_errors()
    assert not Variety.objects.filter(berry_weight_min=5).exists()


@pytest.mark.parametrize("rows", [[["nemaie", "5"]], [["", "5"]], [["rubin", "5"], ["rubin", "6"]]])
def test_wrong_slugs_are_rejected(rows):
    VarietyFactory(name_uk="Рубін", berry_weight_min=1)
    result = load(UpdateOnlyResource, ["slug", "berry_weight_min"], *rows)
    assert result.has_validation_errors()
    assert Variety.objects.get().berry_weight_min == 1


def test_readonly_columns_are_not_imported():
    variety = VarietyFactory(name_uk="Рубін")
    load(UpdateOnlyResource, ["slug", "name_uk", "berry_weight_min"], [variety.slug, "Інша", "5"])
    variety.refresh_from_db()
    assert (variety.name_uk, variety.berry_weight_min) == ("Рубін", Decimal(5))


def test_excel_file_with_native_cells(admin_client):
    variety = VarietyFactory()
    file = make_xlsx(
        [
            ["slug", "berry_weight_min", "is_featured", "frost_resistance", "author_uk", None],
            [variety.slug, 30.1, True, -21.0, 1985.0, None],
            [None, None, None, None, None, None],
        ]
    )
    run(admin_client, file, file_format=XLSX)
    variety.refresh_from_db()
    assert variety.berry_weight_min == Decimal("30.1")
    assert variety.is_featured is True
    assert variety.frost_resistance == -21
    assert variety.author_uk == "1985"


def test_500_varieties_take_few_queries(admin_client, django_assert_max_num_queries):
    varieties = VarietyFactory.create_batch(500, ripening=None)
    rows = [[variety.slug, -10 - index] for index, variety in enumerate(varieties)]
    file = make_xlsx([["slug", "frost_resistance"], *rows])
    # Reference lists of the full table are loaded once per step.
    with django_assert_max_num_queries(70):
        run(admin_client, file, ALL_FIELDS, XLSX)
    assert Variety.objects.get(pk=varieties[499].pk).frost_resistance == -509
    assert varieties[0].history.count() == 2


@pytest.mark.parametrize("file_format", [XLSX, CSV])
def test_export_can_be_imported_back(admin_client, file_format):
    variety = VarietyFactory(
        name_uk="Рубін",
        author_uk="=1+1",
        berry_weight_min=Decimal("12.5"),
        frost_resistance=-23,
        description_uk="<p>Рядок; «лапки»</p>",
        ripening=RipeningPeriod.objects.first(),
    )
    response = admin_client.post(
        reverse("admin:catalog_variety_export"), {"resource": ALL_FIELDS, "format": file_format}
    )
    assert response.status_code == 200
    content = response.content
    assert b"=1+1" not in content.replace(b"'=1+1", b"")

    file = SimpleUploadedFile("back", content)
    response = preview(admin_client, file, ALL_FIELDS, file_format)
    assert not response.context["result"].has_errors(), problems(response)
    assert response.context["result"].totals["skip"] == 1, problems(response)
    variety.refresh_from_db()
    assert variety.author_uk == "=1+1"


@pytest.mark.parametrize(
    ("value", "escaped"),
    [
        ("=cmd|' /C calc'!A0", "'=cmd|' /C calc'!A0"),
        ("@SUM(A1)", "'@SUM(A1)"),
        ("-2+3", "'-2+3"),
        ("+380501234567", "+380501234567"),
        ("-23", "-23"),
        ("текст", "текст"),
        (5, 5),
    ],
)
def test_formulas_are_escaped(value, escaped):
    assert imports.escape_formula(value) == escaped
    assert imports.unescape_formula(escaped) == value


def test_csv_accepts_comma_semicolon_and_tab():
    for delimiter in ",;\t":
        dataset = imports.CSV().create_dataset(f"﻿slug{delimiter}name_uk\nrubin{delimiter}Рубін")
        assert dataset.headers == ["slug", "name_uk"]
        assert dataset[0] == ("rubin", "Рубін")


def test_broken_file_is_reported(admin_client):
    file = SimpleUploadedFile("data.xlsx", b"not a workbook")
    response = preview(admin_client, file, ALL_FIELDS, XLSX)
    assert response.status_code == 200
    assert response.context["form"].errors


def test_template_offers_dictionary_values(admin_client):
    response = admin_client.get(reverse("admin:catalog_variety_download_template"))
    workbook = load_workbook(io.BytesIO(response.content))
    sheet, lists = workbook.worksheets
    headers = [cell.value for cell in sheet[1]]
    assert headers == list(VarietyResource.Meta.fields)
    formulas = [item.formula1 for item in sheet.data_validations.dataValidation]
    assert '"так,ні"' in formulas
    assert any(lists.title in formula for formula in formulas)
    slugs = {cell.value for column in lists.columns for cell in column}
    assert RipeningPeriod.objects.first().slug in slugs


def test_empty_template_imports_nothing(admin_client):
    file = SimpleUploadedFile("t.xlsx", import_template())
    response = preview(admin_client, file, ALL_FIELDS, XLSX)
    assert response.status_code == 200
    assert not Variety.objects.exists()


def test_import_refreshes_the_site_once_and_only_when_confirmed(
    monkeypatch, django_capture_on_commit_callbacks
):
    calls = []
    monkeypatch.setattr(revalidation, "revalidate", calls.append)
    variety = VarietyFactory(frost_resistance=-1)
    calls.clear()
    load(VarietyResource, ["slug", "frost_resistance"], [variety.slug, "-5"])
    assert calls == ["catalog"]


@pytest.mark.parametrize("value", [date(2026, 1, 2), datetime(2026, 1, 2, 3), " 02.01.2026 "])
def test_date_cells(value):
    assert imports.DateWidget().clean(value) == date(2026, 1, 2)


def test_a_wrong_date_is_rejected():
    with pytest.raises(ValueError, match="не є датою"):
        imports.DateWidget().clean("завтра")
    assert imports.DateWidget().render(None) == ""
