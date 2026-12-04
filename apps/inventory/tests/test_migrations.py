"""The data migration that moves variety prices into products, both ways."""

from decimal import Decimal

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

BEFORE = [("inventory", "0001_initial"), ("catalog", "0004_variety_history")]


def migrate(targets):
    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(targets)
    return executor.loader.project_state(targets).apps


def latest() -> list[tuple[str, str]]:
    executor = MigrationExecutor(connection)
    return executor.loader.graph.leaf_nodes()


# PostgreSQL rolls back schema changes too, so the test runs inside the usual test transaction:
# a transactional test would flush the rows of data migrations (dictionaries, roles) for the
# tests that follow it. Constraints are checked at once, so inserted rows leave no pending
# trigger events that would block ALTER TABLE.
@pytest.mark.django_db
def test_prices_move_into_products_and_back():
    with connection.cursor() as cursor:
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
    try:
        old = migrate(BEFORE)
        Variety = old.get_model("catalog", "Variety")
        Variety.objects.create(
            slug="rubin",
            name_uk="Рубін",
            cutting_price=Decimal("30"),
            cutting_available=True,
            sapling_price=None,
        )
        Variety.objects.create(slug="agat", name_uk="Агат", sapling_price=Decimal("90"))

        new = migrate(latest())
        Product = new.get_model("inventory", "Product")
        products = Product.objects.order_by("variety__slug", "kind")
        assert [(p.variety.slug, p.kind, p.price, p.on_hand) for p in products] == [
            ("agat", "sapling", Decimal("90.00"), 0),
            ("rubin", "cutting", Decimal("30.00"), 0),
        ]
        products.filter(variety__slug="agat").update(on_hand=3, price=Decimal("95"))

        old = migrate(BEFORE)
        Variety = old.get_model("catalog", "Variety")
        agat = Variety.objects.get(slug="agat")
        assert (agat.sapling_price, agat.sapling_available) == (Decimal("95.00"), True)
        rubin = Variety.objects.get(slug="rubin")
        assert (rubin.cutting_price, rubin.cutting_available) == (Decimal("30.00"), False)
    finally:
        migrate(latest())
