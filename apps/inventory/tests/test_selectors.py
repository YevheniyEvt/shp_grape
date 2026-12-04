"""What can be ordered now, low stock and sales windows."""

from datetime import date

import pytest
from django.core.exceptions import ValidationError

from apps.catalog.tests.factories import VarietyFactory
from apps.inventory import selectors
from apps.inventory.models import Product, SalesWindow, Unit, unit_of
from apps.inventory.selectors import Reason
from apps.inventory.tests.factories import (
    SalesWindowFactory,
    StockNotificationFactory,
    add_product,
)

pytestmark = pytest.mark.django_db

DAY = date(2026, 9, 15)


def test_units_follow_the_kind():
    assert unit_of("grapes") == Unit.KILOGRAM
    assert unit_of("cutting") == unit_of("sapling") == Unit.PIECE
    product = Product(kind="grapes")
    assert product.get_unit_display() == "кг"


def test_kinds_without_windows_are_always_open():
    assert selectors.open_kinds(DAY) == {"cutting", "sapling", "grapes"}


def test_kinds_with_windows_are_open_only_inside_them():
    SalesWindowFactory(kind="grapes", opens_on=date(2026, 8, 1), closes_on=date(2026, 9, 1))
    SalesWindowFactory(kind="grapes", opens_on=date(2026, 9, 10), closes_on=date(2026, 9, 15))
    SalesWindowFactory(kind="sapling", opens_on=date(2026, 3, 1), closes_on=date(2026, 5, 1))
    assert selectors.open_kinds(DAY) == {"cutting", "grapes"}
    assert selectors.open_kinds(date(2026, 9, 16)) == {"cutting"}
    assert selectors.open_kinds(date(2026, 4, 1)) == {"cutting", "sapling"}


def test_offer_reasons():
    variety = VarietyFactory()
    kinds = {"cutting", "sapling"}
    in_stock = add_product(variety, "cutting", 10, stock=50)
    low = add_product(VarietyFactory(), "cutting", 10, stock=5)
    empty = add_product(variety, "sapling", 10)
    season = add_product(variety, "grapes", 80, stock=3)
    inactive = add_product(VarietyFactory(), "sapling", 10, stock=3, is_active=False)

    offers = {
        name: selectors.offer(product, kinds)
        for name, product in [
            ("in_stock", in_stock),
            ("low", low),
            ("empty", empty),
            ("season", season),
            ("inactive", inactive),
        ]
    }
    assert offers["in_stock"].orderable
    assert (offers["in_stock"].available, offers["in_stock"].stock_left) == (50, None)
    assert (offers["low"].stock_left, offers["low"].reason) == (5, None)
    assert (offers["empty"].reason, offers["empty"].stock_left) == (Reason.OUT_OF_STOCK, None)
    assert offers["season"].reason == Reason.OUT_OF_SEASON
    assert offers["season"].unit == Unit.KILOGRAM
    assert offers["inactive"].reason == Reason.INACTIVE
    assert (offers["in_stock"].kind, offers["in_stock"].price) == ("cutting", 10)


def test_variety_offers_are_in_kind_order():
    variety = VarietyFactory()
    for kind in ("grapes", "cutting", "sapling"):
        add_product(variety, kind, 10)
    Product.objects.filter(kind="sapling").update(is_active=False)
    variety = type(variety).objects.prefetch_related(selectors.active_products_prefetch()).get()
    kinds = [offer.kind for offer in selectors.variety_offers(variety, {"cutting"})]
    assert kinds == ["cutting", "grapes"]


def test_low_stock_products():
    low = add_product(VarietyFactory(), "cutting", 10, stock=2)
    empty = add_product(VarietyFactory(), "sapling", 10)
    add_product(VarietyFactory(), "cutting", 10, stock=6)
    add_product(VarietyFactory(is_published=False), "cutting", 10)
    add_product(VarietyFactory(), "cutting", 10, is_active=False)
    custom = add_product(VarietyFactory(), "grapes", 10, stock=20, low_stock_threshold=25)
    assert list(selectors.low_stock_products()) == [empty, low, custom]


def test_current_windows_and_waiting_notifications():
    past = SalesWindowFactory(opens_on=date(2026, 1, 1), closes_on=date(2026, 2, 1))
    now = SalesWindowFactory(opens_on=date(2026, 9, 1), closes_on=date(2026, 9, 30))
    later = SalesWindowFactory(opens_on=date(2027, 8, 1), closes_on=date(2027, 10, 31))
    assert list(selectors.current_windows(DAY)) == [now, later]
    assert past not in selectors.current_windows()

    waiting = StockNotificationFactory()
    StockNotificationFactory(notified_at="2026-12-01T00:00Z")
    assert list(selectors.waiting_notifications()) == [waiting]


def test_window_cannot_close_before_it_opens():
    window = SalesWindow(kind="grapes", opens_on=date(2026, 9, 2), closes_on=date(2026, 9, 1))
    with pytest.raises(ValidationError):
        window.clean()
    window.closes_on = date(2026, 9, 2)
    window.clean()
    assert str(window).endswith("02.09.2026–02.09.2026")


def test_string_forms():
    product = add_product(VarietyFactory(name_uk="Рубін"), "cutting", 10, stock=1)
    assert str(product) == "Рубін (живець)"
    assert str(product.movements.get()) == "надходження: Рубін (живець)"
    assert str(StockNotificationFactory(product=product)) == "Рубін (живець)"
