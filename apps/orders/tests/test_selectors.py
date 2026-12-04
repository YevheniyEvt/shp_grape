from datetime import date
from decimal import Decimal

import pytest

from apps.catalog.tests.factories import VarietyFactory, VarietyPhotoFactory
from apps.inventory.tests.factories import SalesWindowFactory, add_product
from apps.orders.models import MAX_ITEM_QUANTITY
from apps.orders.selectors import CartItem, Problem, cart_lines, merge_items

pytestmark = pytest.mark.django_db


def test_merge_items_joins_repeated_products():
    items = [
        CartItem("a", "cutting", 2, Decimal("10")),
        CartItem("a", "sapling", 1),
        CartItem("a", "cutting", 3, Decimal("12")),
    ]
    assert merge_items(items) == [
        CartItem("a", "cutting", 5, Decimal("10")),
        CartItem("a", "sapling", 1),
    ]


def test_merge_items_caps_quantity():
    items = [CartItem("a", "cutting", MAX_ITEM_QUANTITY), CartItem("a", "cutting", 5)]
    assert merge_items(items)[0].quantity == MAX_ITEM_QUANTITY


def test_cart_lines_ok(variety):
    [line] = cart_lines([CartItem("rubin", "sapling", 2)])
    assert line.variety == variety
    assert line.product.kind == "sapling"
    assert line.price == Decimal("120.00")
    assert line.available
    assert line.stock == 20
    assert line.unit == "pcs"
    assert line.problem is None
    assert line.line_total == Decimal("240.00")


def test_cart_lines_problems(variety, sold_out):
    add_product(VarietyFactory(slug="hidden", is_published=False), "cutting", 1, stock=5)
    add_product(variety, "grapes", 80, stock=5)
    SalesWindowFactory(kind="grapes", opens_on=date(2020, 8, 1), closes_on=date(2020, 10, 31))
    lines = cart_lines(
        [
            CartItem("rubin", "cutting", 1, Decimal("30.00")),
            CartItem("rubin", "sapling", 1, Decimal("100.00")),
            CartItem("sapfir", "cutting", 1),
            CartItem("sapfir", "sapling", 1),
            CartItem("hidden", "cutting", 1),
            CartItem("missing", "cutting", 1),
            CartItem("rubin", "grapes", 1),
        ]
    )
    assert [line.problem for line in lines] == [
        None,
        Problem.PRICE_CHANGED,
        Problem.UNAVAILABLE,
        Problem.UNAVAILABLE,
        Problem.NOT_FOUND,
        Problem.NOT_FOUND,
        Problem.OUT_OF_SEASON,
    ]
    assert lines[1].price == Decimal("120.00")
    assert (lines[2].price, lines[2].stock) == (Decimal("40.00"), 0)
    assert lines[3].price is None
    assert lines[4].line_total == 0
    assert lines[6].unit == "kg"


def test_cart_lines_more_than_in_stock(variety):
    variety.products.filter(kind="cutting").update(reserved=17)
    [line] = cart_lines([CartItem("rubin", "cutting", 5, Decimal("30.00"))])
    assert line.problem == Problem.INSUFFICIENT_STOCK
    assert (line.stock, line.available) == (3, True)


def test_cart_lines_inactive_product(variety):
    variety.products.filter(kind="cutting").update(is_active=False)
    [line] = cart_lines([CartItem("rubin", "cutting", 1)])
    assert line.problem == Problem.UNAVAILABLE


def test_cart_lines_constant_queries(django_assert_max_num_queries):
    for index in range(5):
        variety = VarietyFactory(slug=f"v{index}")
        VarietyPhotoFactory(variety=variety)
        add_product(variety, "cutting", 10, stock=1)
    # Varieties, photos, products and the sales windows (two queries).
    with django_assert_max_num_queries(5):
        lines = cart_lines([CartItem(f"v{index}", "cutting", 1) for index in range(5)])
        assert all(line.variety.card_photos for line in lines)
