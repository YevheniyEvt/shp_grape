"""Stock movements: receipts, write-offs, stocktaking, order reserves and the journal."""

import pytest
from django.db.utils import IntegrityError

from apps.catalog.tests.factories import VarietyFactory
from apps.core import revalidation
from apps.inventory import services
from apps.inventory.models import Product, StockMovement, StockNotification
from apps.inventory.selectors import OrderStock, journal_totals
from apps.inventory.services import NONE, RESERVED, SHIPPED, Change, StockError
from apps.inventory.tests.factories import ProductFactory, add_product
from apps.orders.tests.factories import OrderFactory

pytestmark = pytest.mark.django_db

Type = StockMovement.Type


def state(product: Product) -> tuple[int, int]:
    product.refresh_from_db()
    assert journal_totals(product) == (product.on_hand, product.reserved)
    return product.on_hand, product.reserved


def test_receive_write_off_and_count(admin_user):
    product = ProductFactory()
    services.receive(product, 10, user=admin_user, comment="Осіння партія")
    assert state(product) == (10, 0)
    services.write_off(product, 3)
    assert state(product) == (7, 0)
    services.count(product, 12)
    assert state(product) == (12, 0)
    services.count(product, 12)  # nothing to change, nothing in the journal

    movements = list(product.movements.order_by("pk"))
    assert [(m.type, m.on_hand_delta) for m in movements] == [
        (Type.RECEIPT, 10),
        (Type.WRITE_OFF, -3),
        (Type.COUNT, 5),
    ]
    assert (movements[0].user, movements[0].comment) == (admin_user, "Осіння партія")


@pytest.mark.parametrize("quantity", [0, -1])
def test_quantities_must_be_positive(quantity):
    product = ProductFactory()
    with pytest.raises(ValueError, match="positive"):
        services.receive(product, quantity)
    with pytest.raises(ValueError, match="positive"):
        services.write_off(product, quantity)
    with pytest.raises(ValueError, match="negative"):
        services.count(product, -1)


def test_write_off_keeps_the_reserves():
    product = add_product(VarietyFactory(), "cutting", 10, stock=5)
    services.apply([Change(product.pk, Type.RESERVE, reserved=4)])
    with pytest.raises(StockError) as error:
        services.write_off(product, 2)
    assert "1:" in str(error.value)
    assert state(product) == (5, 4)


def test_count_cannot_go_below_the_reserves():
    product = add_product(VarietyFactory(), "cutting", 10, stock=5)
    services.apply([Change(product.pk, Type.RESERVE, reserved=4)])
    with pytest.raises(StockError) as error:
        services.count(product, 3)
    assert error.value.product == product
    assert "4" in str(error.value)
    assert state(product) == (5, 4)


def test_impossible_changes_are_refused_and_change_nothing():
    first = add_product(VarietyFactory(), "cutting", 10, stock=2)
    second = add_product(VarietyFactory(), "cutting", 10, stock=2)
    with pytest.raises(StockError):
        services.apply(
            [
                Change(first.pk, Type.RESERVE, reserved=1),
                Change(second.pk, Type.RESERVE, reserved=3),
            ]
        )
    assert state(first) == (2, 0)
    with pytest.raises(StockError):
        services.apply([Change(first.pk, Type.RELEASE, reserved=-1)])
    with pytest.raises(StockError):
        services.apply([Change(first.pk, Type.SHIPMENT, on_hand=-3)])
    assert not StockMovement.objects.exclude(type=Type.RECEIPT).exists()


def test_empty_changes_do_nothing(django_assert_num_queries):
    with django_assert_num_queries(0):
        services.apply([Change(1, Type.RESERVE)])


def test_the_database_refuses_reserves_above_the_stock():
    product = ProductFactory()
    with pytest.raises(IntegrityError):
        Product.objects.filter(pk=product.pk).update(reserved=1)


def test_changes_refresh_the_site(monkeypatch):
    tags = []
    product = ProductFactory()
    monkeypatch.setattr(revalidation, "revalidate", tags.append)
    services.receive(product, 1)
    assert tags == ["catalog"]


def test_free_stock_again_notifies_the_waiting_customers(django_capture_on_commit_callbacks):
    product = add_product(VarietyFactory(), "cutting", 10, stock=1)
    with django_capture_on_commit_callbacks() as callbacks:
        services.write_off(product, 1)
    assert callbacks == []
    with django_capture_on_commit_callbacks() as callbacks:
        services.receive(product, 3)
        services.receive(product, 3)  # already available: no second notice
    assert len(callbacks) == 1


@pytest.mark.parametrize(
    ("held", "state_name", "expected"),
    [
        (OrderStock(), RESERVED, [(Type.RESERVE, 0, 3)]),
        (OrderStock(), SHIPPED, [(Type.RESERVE, 0, 3), (Type.SHIPMENT, -3, -3)]),
        (OrderStock(), NONE, []),
        (OrderStock(reserved=3), RESERVED, []),
        (OrderStock(reserved=3), NONE, [(Type.RELEASE, 0, -3)]),
        (OrderStock(reserved=3), SHIPPED, [(Type.SHIPMENT, -3, -3)]),
        (OrderStock(shipped=3), SHIPPED, []),
        (OrderStock(shipped=3), NONE, [(Type.RETURN, 3, 0)]),
        (OrderStock(shipped=3), RESERVED, [(Type.RETURN, 3, 0), (Type.RESERVE, 0, 3)]),
        (OrderStock(reserved=5), RESERVED, [(Type.RELEASE, 0, -2)]),
    ],
)
def test_order_changes(held, state_name, expected):
    changes = services.order_changes({7: 3}, {7: held}, state_name)
    assert [(c.type, c.on_hand, c.reserved) for c in changes] == expected
    assert {c.product_id for c in changes} <= {7}


def test_order_changes_release_products_no_longer_ordered():
    changes = services.order_changes({}, {7: OrderStock(reserved=2)}, RESERVED)
    assert [(c.type, c.reserved) for c in changes] == [(Type.RELEASE, -2)]


def test_sync_order_is_repeatable():
    product = add_product(VarietyFactory(), "cutting", 10, stock=5)
    order = OrderFactory()
    for _ in range(2):
        services.sync_order(order, {product.pk: 2}, RESERVED)
    assert state(product) == (5, 2)
    assert product.movements.filter(order=order).count() == 1


def test_subscribe_is_idempotent_until_notified():
    product = ProductFactory()
    first = services.subscribe(product, " Buyer@Example.com ", "en")
    assert services.subscribe(product, "buyer@example.com", "uk") == first
    assert (first.email, first.language) == ("buyer@example.com", "en")
    StockNotification.objects.update(notified_at="2026-12-01T00:00Z")
    assert services.subscribe(product, "buyer@example.com", "uk") != first
