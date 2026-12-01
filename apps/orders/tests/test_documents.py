"""Printed documents, the picking list, export and the history of bulk status changes."""

import io
from decimal import Decimal

import pytest
from django.urls import reverse
from openpyxl import load_workbook

from apps.catalog.tests.factories import VarietyFactory
from apps.core.formats import money
from apps.orders import documents, services
from apps.orders.models import Order
from apps.orders.selectors import PickingLine, picking_list
from apps.orders.tests.factories import OrderFactory, OrderItemFactory

pytestmark = pytest.mark.django_db


def orders():
    return list(Order.objects.prefetch_related("items__variety"))


def test_picking_list_joins_items_of_all_orders():
    variety = VarietyFactory(name_uk="Рубін", name_en="Ruby")
    first, second = OrderFactory(), OrderFactory(language="en")
    OrderItemFactory(order=first, variety=variety, variety_name="Рубін", quantity=2)
    OrderItemFactory(order=first, variety=variety, kind="sapling", quantity=1)
    OrderItemFactory(order=second, variety=variety, variety_name="Ruby", quantity=3)
    OrderItemFactory(order=second, variety=None, variety_name="Агат", quantity=1)

    assert picking_list(orders()) == [
        PickingLine("Агат", "cutting", 1),
        PickingLine("Рубін", "cutting", 5),
        PickingLine("Рубін", "sapling", 1),
    ]


def test_invoices_have_a_page_per_order():
    for _number in range(3):
        order = OrderFactory(comment="Довгий коментар " * 30)
        OrderItemFactory(order=order)
    pdf = documents.invoices_pdf(orders())
    assert pdf.startswith(b"%PDF")
    assert pdf.count(b"/Type /Page\n") == 3


def test_documents_survive_any_characters_customers_write():
    order = OrderFactory(full_name="Їжак 🍇 «Ґедзь» ​", comment="<b>&</b>\n\t**жирний** 葡萄")
    OrderItemFactory(order=order, variety_name="Сорт 🍇")
    assert documents.invoices_pdf(orders()).startswith(b"%PDF")
    assert documents.picking_list_pdf(orders()).startswith(b"%PDF")


@pytest.mark.parametrize("action", ["print_invoices", "print_picking_list"])
def test_print_actions(admin_client, action):
    order = OrderFactory()
    OrderItemFactory(order=order)
    response = admin_client.post(
        reverse("admin:orders_order_changelist"),
        {"action": action, "_selected_action": [order.pk]},
    )
    assert response["Content-Type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")


def test_money():
    assert money(Decimal("1234.5")) == "1 234,50"


def test_bulk_status_change_is_in_the_history(admin_client, admin_user):
    order, done = OrderFactory(), OrderFactory(status=Order.Status.DONE)
    admin_client.post(
        reverse("admin:orders_order_changelist"),
        {"action": "mark_done", "_selected_action": [order.pk, done.pk]},
    )
    record = order.history.first()
    assert (record.status, record.history_user) == (Order.Status.DONE, admin_user)
    # Nothing changed, so nothing is recorded.
    assert done.history.count() == 1


def test_set_status_updates_the_timestamp():
    order = OrderFactory()
    before = order.updated_at
    assert services.set_status(Order.objects.all(), Order.Status.SHIPPED) == 1
    order.refresh_from_db()
    assert order.updated_at > before


def export(client, resource: str, query: str = ""):
    url = reverse("admin:orders_order_export") + query
    response = client.post(url, {"resource": resource, "format": "0"})
    sheet = load_workbook(io.BytesIO(response.content)).active
    header, *rows = sheet.iter_rows(values_only=True)
    return [dict(zip(header, row, strict=True)) for row in rows]


def test_orders_export(admin_client):
    order = OrderFactory(full_name="=HYPERLINK(1)", phone="+380501234567", total=Decimal(60))
    OrderItemFactory(order=order, variety_name="Рубін", quantity=2)
    row = export(admin_client, "0")[0]
    assert row["number"] == order.number
    assert row["full_name"] == "'=HYPERLINK(1)"
    assert row["phone"] == "+380501234567"
    assert row["status"] == "нове"
    assert row["items"] == "Рубін (живець) × 2"
    assert len(row["created_at"]) == 16


def test_order_items_export_follows_the_list_filters(admin_client):
    new, done = OrderFactory(), OrderFactory(status=Order.Status.DONE)
    OrderItemFactory(order=new, quantity=2, unit_price=Decimal(30))
    OrderItemFactory(order=done)
    rows = export(admin_client, "1", "?status__exact=new")
    assert [row["number"] for row in rows] == [new.number]
    assert Decimal(str(rows[0]["line_total"])) == 60


def test_orders_cannot_be_imported(admin_client):
    from django.urls import NoReverseMatch

    with pytest.raises(NoReverseMatch):
        reverse("admin:orders_order_import")
