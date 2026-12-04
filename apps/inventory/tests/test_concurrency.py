"""Acceptance criterion: two customers cannot buy the same last unit.

Two threads need committed data, so this test cannot run inside the usual test transaction.
It is not a transactional test either: their flush would also delete the rows of data
migrations (dictionaries, roles) that the next tests on the reused database rely on. Instead it
commits its own rows and deletes exactly them afterwards.
"""

import threading
from decimal import Decimal

import pytest
from django.db import connection

from apps.catalog.models import Variety
from apps.catalog.tests.factories import VarietyFactory
from apps.inventory.selectors import journal_totals
from apps.inventory.tests.factories import add_product
from apps.orders import services as orders
from apps.orders.models import Order
from apps.orders.selectors import CartItem, Problem

CUSTOMER = {"full_name": "Іван Тестовий", "phone": "+380509999999"}
SLUG = "ostannii-test"


def remove_test_rows() -> None:
    placed = Order.objects.filter(phone=CUSTOMER["phone"])
    Order.history.filter(id__in=placed.values("pk")).delete()
    placed.delete()
    varieties = Variety.objects.filter(slug=SLUG)
    Variety.history.filter(id__in=varieties.values("pk")).delete()
    varieties.delete()  # products, their movements and requests cascade


@pytest.fixture
def committed_db(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock():
        remove_test_rows()
        try:
            yield
        finally:
            remove_test_rows()


@pytest.mark.usefixtures("committed_db")
def test_concurrent_orders_cannot_take_the_same_last_unit():
    product = add_product(VarietyFactory(slug=SLUG), "sapling", "120.00", stock=1)
    start = threading.Barrier(2)
    results: list[object] = []
    lock = threading.Lock()

    def buy() -> None:
        try:
            start.wait(timeout=10)
            try:
                orders.place_order(CUSTOMER, [CartItem(SLUG, "sapling", 1)], "uk")
                outcome: object = "ok"
            except orders.OrderRejected as rejected:
                outcome = rejected.lines[0].problem
            with lock:
                results.append(outcome)
        finally:
            connection.close()

    threads = [threading.Thread(target=buy) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert sorted(map(str, results)) == sorted(["ok", str(Problem.UNAVAILABLE)])
    placed = Order.objects.filter(phone=CUSTOMER["phone"])
    assert placed.count() == 1
    assert placed.get().total == Decimal("120.00")
    product.refresh_from_db()
    assert (product.on_hand, product.reserved) == (1, 1)
    assert journal_totals(product) == (1, 1)
