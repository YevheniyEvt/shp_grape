"""factory-boy factories of the inventory."""

from decimal import Decimal

import factory
from factory.django import DjangoModelFactory

from apps.catalog.tests.factories import VarietyFactory
from apps.inventory.models import Product, SalesWindow, StockNotification


class ProductFactory(DjangoModelFactory):
    """A product; pass `stock=N` to receive N units through the journal."""

    variety = factory.SubFactory(VarietyFactory)
    kind = "cutting"
    price = Decimal("30.00")

    class Meta:
        model = Product
        skip_postgeneration_save = True

    @factory.post_generation
    def stock(product: Product, create: bool, extracted: int | None, **kwargs) -> None:
        if create and extracted:
            from apps.inventory import services

            services.receive(product, extracted)
            product.refresh_from_db()


class SalesWindowFactory(DjangoModelFactory):
    kind = "grapes"
    opens_on = factory.Faker("past_date")
    closes_on = factory.Faker("future_date")
    banner_uk = "Виноград уже продається"

    class Meta:
        model = SalesWindow


class StockNotificationFactory(DjangoModelFactory):
    product = factory.SubFactory(ProductFactory)
    email = factory.Sequence(lambda n: f"buyer{n}@example.com")

    class Meta:
        model = StockNotification


def add_product(variety, kind: str, price, stock: int = 0, **fields) -> Product:
    """A product of `variety` with `stock` free units."""
    return ProductFactory(
        variety=variety, kind=kind, price=Decimal(str(price)), stock=stock, **fields
    )
