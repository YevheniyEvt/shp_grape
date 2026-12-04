"""The inventory admin: products, stock changes, the stock table, the journal and the dashboard."""

import io
from datetime import date

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from openpyxl import Workbook, load_workbook

from apps.catalog.tests.factories import VarietyFactory
from apps.inventory import stock_import
from apps.inventory.models import Product, StockMovement
from apps.inventory.selectors import journal_totals
from apps.inventory.tests.factories import (
    SalesWindowFactory,
    StockNotificationFactory,
    add_product,
)
from apps.orders import services as orders
from apps.orders.selectors import CartItem

pytestmark = pytest.mark.django_db

Type = StockMovement.Type


def csv_file(text: str, name: str = "stock.csv") -> SimpleUploadedFile:
    return SimpleUploadedFile(name, text.encode("utf-8-sig"))


def xlsx_file(rows: list[list]) -> SimpleUploadedFile:
    workbook = Workbook()
    for row in rows:
        workbook.active.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return SimpleUploadedFile("stock.xlsx", buffer.getvalue())


# The stock table


def test_import_creates_products_receives_and_counts(admin_user):
    rubin = VarietyFactory(slug="rubin")
    agat = VarietyFactory(slug="agat")
    counted = add_product(agat, "cutting", 20, stock=9)
    text = (
        "slug;kind;name_uk;price;is_active;receive;count;on_hand\n"
        "rubin;саджанець;Рубін;120;;5;;\n"
        "rubin;grapes;;85,5;ні;;;\n"
        "agat;cutting;;25;так;;4;99\n"
    )

    report = stock_import.import_stock(csv_file(text), check_only=False, user=admin_user)

    assert report.errors == []
    assert (report.created, report.updated, report.received, report.counted) == (2, 1, 1, 1)
    sapling = rubin.products.get(kind="sapling")
    assert (sapling.price, sapling.on_hand) == (120, 5)
    grapes = rubin.products.get(kind="grapes")
    assert (grapes.price, grapes.is_active, grapes.on_hand) == (85.5, False, 0)
    counted.refresh_from_db()
    assert (counted.price, counted.on_hand) == (25, 4)
    movement = sapling.movements.get()
    assert (movement.type, movement.user, movement.comment) == (
        Type.RECEIPT,
        admin_user,
        "Імпорт з файлу",
    )


def test_check_only_changes_nothing():
    VarietyFactory(slug="rubin")
    report = stock_import.import_stock(
        csv_file("slug,kind,price,receive\nrubin,cutting,30,5"), check_only=True
    )
    assert (report.errors, report.created, report.received) == ([], 1, 1)
    assert not Product.objects.exists()


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ("nemaie,cutting,1,", "nemaie"),
        ("rubin,wine,1,", "wine"),
        ("rubin,grapes,,", "ціна"),
        ("rubin,cutting,дорого,", "не є числом"),
        ("rubin,cutting,-5,", "0"),
        ("rubin,cutting,30,0", "додатн"),
        ("rubin,cutting,30,2.5", "цілим"),
    ],
)
def test_bad_rows_cancel_the_whole_file(row, message):
    VarietyFactory(slug="rubin")
    VarietyFactory(slug="agat")
    text = f"slug,kind,price,receive\nagat,cutting,10,3\n{row}"
    report = stock_import.import_stock(csv_file(text), check_only=False)
    assert report.errors
    assert report.errors[0][0] == 3
    assert message in report.errors[0][1]
    assert not Product.objects.exists()


def test_rows_with_both_operations_repeats_and_stock_errors():
    product = add_product(VarietyFactory(slug="rubin"), "cutting", 10, stock=5)
    orders.place_order(
        {"full_name": "Іван", "phone": "+380501234567"}, [CartItem("rubin", "cutting", 4)], "uk"
    )
    rows = [
        ("rubin,cutting,,1,1", "не обидва"),
        ("rubin,cutting,,,-1", "від'ємним"),
        ("rubin,cutting,,,2", "4"),
    ]
    for row, message in rows:
        text = f"slug,kind,price,receive,count\n{row}"
        report = stock_import.import_stock(csv_file(text), check_only=False)
        assert message in report.errors[0][1], report.errors
    text = "slug,kind,price\nrubin,cutting,11\nrubin,живець,12"
    report = stock_import.import_stock(csv_file(text), check_only=False)
    assert report.errors[0][0] == 3
    product.refresh_from_db()
    assert (product.price, product.on_hand, product.reserved) == (10, 5, 4)


@pytest.mark.parametrize(
    ("file", "message"),
    [
        (csv_file("slug,kind,prise\nrubin,cutting,1"), "prise"),
        (csv_file("slug,price\nrubin,1"), "kind"),
        (csv_file("x", name="stock.txt"), "XLSX"),
    ],
)
def test_wrong_files_are_rejected(file, message):
    report = stock_import.import_stock(file, check_only=False)
    assert report.errors[0][0] == 0
    assert message in report.errors[0][1]


def test_too_many_rows(monkeypatch):
    monkeypatch.setattr(stock_import, "MAX_ROWS", 1)
    report = stock_import.import_stock(
        csv_file("slug,kind\na,cutting\nb,cutting"), check_only=False
    )
    assert "1" in report.errors[0][1]


def test_export_can_be_filled_and_imported_back(admin_client):
    variety = VarietyFactory(slug="rubin", name_uk="=Рубін")
    product = add_product(variety, "cutting", "30.50", stock=7)
    add_product(variety, "grapes", 80, is_active=False)

    response = admin_client.get(reverse("admin:inventory_product_export_stock"))

    sheet = load_workbook(io.BytesIO(response.content)).active
    rows = [[cell.value for cell in row] for row in sheet.iter_rows()]
    assert rows[0] == list(stock_import.COLUMNS)
    assert rows[1][:8] == ["rubin", "cutting", "'=Рубін", 30.5, "так", 7, 0, 7]
    assert rows[2][4] == "ні"
    rows[1][rows[0].index("receive")] = 3
    report = stock_import.import_stock(xlsx_file(rows), check_only=False)
    assert report.errors == []
    product.refresh_from_db()
    assert product.on_hand == 10
    assert report.updated == 0


# Admin pages


def test_product_list_shows_free_stock_and_filters(admin_client):
    variety = VarietyFactory(name_uk="Рубін")
    add_product(variety, "cutting", 10, stock=50)
    add_product(variety, "sapling", 10, stock=2)
    add_product(variety, "grapes", 10)
    url = reverse("admin:inventory_product_changelist")

    html = admin_client.get(url).content.decode()
    assert "50 шт." in html
    assert "0 кг" in html
    # Each badge is coloured by its stock level, not shown as a grey "success" label.
    for colour in ("bg-green-100", "bg-orange-100", "bg-red-100"):
        assert colour in html
    assert len(admin_client.get(url, {"stock": "low"}).context["cl"].result_list) == 2
    assert len(admin_client.get(url, {"stock": "out"}).context["cl"].result_list) == 1
    assert admin_client.get(url, {"o": "7"}).status_code == 200


def test_change_stock_form(admin_client):
    product = add_product(VarietyFactory(), "cutting", 10, stock=3)
    url = reverse("admin:inventory_product_change_stock", args=[product.pk])
    assert "Змінити залишок" in admin_client.get(url).content.decode()

    response = admin_client.post(url, {"operation": "write_off", "quantity": "5"})
    assert response.status_code == 200
    assert response.context["form"].errors["quantity"]
    response = admin_client.post(url, {"operation": "receipt", "quantity": "0"})
    assert response.context["form"].errors["quantity"]

    response = admin_client.post(url, {"operation": "count", "quantity": "0", "comment": "Сухі"})
    assert response.status_code == 302
    product.refresh_from_db()
    assert product.on_hand == 0
    assert product.movements.latest("pk").comment == "Сухі"

    change = admin_client.get(reverse("admin:inventory_product_change", args=[product.pk]))
    assert "Сухі" in change.content.decode()


def test_stock_table_pages(admin_client):
    VarietyFactory(slug="rubin")
    url = reverse("admin:inventory_product_import_stock")
    assert admin_client.get(url).status_code == 200

    checked = admin_client.post(
        url, {"table": csv_file("slug,kind,price\nrubin,cutting,9"), "check_only": "on"}
    )
    assert "Нові товари" in checked.content.decode()
    assert not Product.objects.exists()

    applied = admin_client.post(
        url, {"table": csv_file("slug,kind,price\nrubin,cutting,9")}, follow=True
    )
    assert Product.objects.get().price == 9
    assert applied.status_code == 200

    failed = admin_client.post(url, {"table": csv_file("slug,kind,price\nnemaie,cutting,9")})
    assert "nemaie" in failed.content.decode()


def test_journal_is_read_only(admin_client):
    product = add_product(VarietyFactory(), "cutting", 10, stock=3)
    movement = product.movements.get()
    assert admin_client.get(reverse("admin:inventory_stockmovement_changelist")).status_code == 200
    assert admin_client.get(reverse("admin:inventory_stockmovement_add")).status_code == 403
    response = admin_client.post(
        reverse("admin:inventory_stockmovement_delete", args=[movement.pk]), {"post": "yes"}
    )
    assert response.status_code == 403


def test_sales_windows_and_requests_pages(admin_client):
    SalesWindowFactory(opens_on=date(2026, 8, 1), closes_on=date(2026, 10, 31))
    StockNotificationFactory()
    assert admin_client.get(reverse("admin:inventory_saleswindow_changelist")).status_code == 200
    assert admin_client.get(reverse("admin:inventory_saleswindow_add")).status_code == 200
    url = reverse("admin:inventory_stocknotification_changelist")
    assert admin_client.get(url).status_code == 200
    assert admin_client.get(reverse("admin:inventory_stocknotification_add")).status_code == 403


def test_variety_admin_shows_products(admin_client):
    variety = VarietyFactory()
    add_product(variety, "cutting", 30, stock=12)
    html = admin_client.get(reverse("admin:catalog_variety_changelist")).content.decode()
    assert "живець 30,00 · 12 шт." in html
    html = admin_client.get(reverse("admin:catalog_variety_change", args=[variety.pk])).content
    assert b'name="products-0-price"' in html


def test_dashboard_lists_low_stock(admin_client):
    add_product(VarietyFactory(name_uk="Рубін"), "sapling", 10, stock=1)
    StockNotificationFactory()
    html = admin_client.get(reverse("admin:index")).content.decode()
    assert "Закінчується" in html
    assert "Рубін (саджанець)" in html


def test_order_status_form_checks_the_stock(admin_client):
    product = add_product(VarietyFactory(slug="rubin"), "cutting", 10, stock=2)
    customer = {"full_name": "Іван", "phone": "+380501234567"}
    order = orders.place_order(customer, [CartItem("rubin", "cutting", 2)], "uk")
    url = reverse("admin:orders_order_change", args=[order.pk])
    from apps.catalog.tests.test_admin import form_data

    cancel = form_data(admin_client, url) | {"status": "cancelled"}
    assert admin_client.post(url, cancel).status_code == 302
    product.refresh_from_db()
    assert product.reserved == 0

    orders.place_order(customer, [CartItem("rubin", "cutting", 1)], "uk")
    reopen = form_data(admin_client, url) | {"status": "new"}
    response = admin_client.post(url, reopen)
    assert response.status_code == 200
    assert response.context["adminform"].form.errors["status"]
    product.refresh_from_db()
    assert (product.on_hand, product.reserved) == (2, 1)
    assert journal_totals(product) == (2, 1)


def test_order_status_action_reports_stock_errors(admin_client):
    add_product(VarietyFactory(slug="rubin"), "cutting", 10, stock=1)
    customer = {"full_name": "Іван", "phone": "+380501234567"}
    order = orders.place_order(customer, [CartItem("rubin", "cutting", 1)], "uk")
    url = reverse("admin:orders_order_changelist")
    data = {"action": "mark_cancelled", "_selected_action": [order.pk]}
    admin_client.post(url, data)
    orders.place_order(customer, [CartItem("rubin", "cutting", 1)], "uk")

    response = admin_client.post(url, {**data, "action": "mark_new"}, follow=True)

    assert "Нічого не змінено" in response.content.decode()
    order.refresh_from_db()
    assert order.status == "cancelled"
