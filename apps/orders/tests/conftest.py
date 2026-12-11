"""Fixtures of the orders tests."""

from collections.abc import Iterator

import pytest
from django.core.cache import cache

from apps.catalog.models import Variety
from apps.catalog.tests.factories import VarietyFactory
from apps.inventory.tests.factories import add_product
from apps.notifications.models import NotificationRecipient

OWNER_EMAIL = "owner@example.com"


@pytest.fixture(autouse=True)
def _clear_cache() -> Iterator[None]:
    """Throttling counters live in the cache: every test starts with clean limits."""
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def owner_email(db) -> str:
    """The owner, subscribed to every staff notification."""
    NotificationRecipient.objects.create(email=OWNER_EMAIL)
    return OWNER_EMAIL


@pytest.fixture
def variety(db) -> Variety:
    """A variety with both cuttings and saplings in stock (20 of each)."""
    variety = VarietyFactory(slug="rubin", name_uk="Рубін", name_en="Ruby")
    add_product(variety, "cutting", "30.00", stock=20)
    add_product(variety, "sapling", "120.00", stock=20)
    return variety


@pytest.fixture
def sold_out(db) -> Variety:
    """A variety with cuttings that have a price but no stock, and no saplings at all."""
    variety = VarietyFactory(slug="sapfir", name_uk="Сапфір", name_en="Sapphire")
    add_product(variety, "cutting", "40.00")
    return variety
