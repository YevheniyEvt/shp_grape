"""
Move the prices of varieties into products.

Every variety price becomes a product of that kind with the same price. The old flags only said
"available or not", without quantities, so every product starts with an empty stock: the owner
records the real quantities (receipt or stocktaking). The reverse copies the prices back and
marks a product available when it had free stock.
"""

from django.db import migrations

KINDS = ("cutting", "sapling")


def forward(apps, schema_editor):
    Variety = apps.get_model("catalog", "Variety")
    Product = apps.get_model("inventory", "Product")
    for variety in Variety.objects.all():
        for kind in KINDS:
            price = getattr(variety, f"{kind}_price")
            if price is not None:
                Product.objects.get_or_create(variety=variety, kind=kind, defaults={"price": price})


def backward(apps, schema_editor):
    Variety = apps.get_model("catalog", "Variety")
    Product = apps.get_model("inventory", "Product")
    for product in Product.objects.filter(kind__in=KINDS).select_related("variety"):
        variety = product.variety
        setattr(variety, f"{product.kind}_price", product.price)
        setattr(
            variety,
            f"{product.kind}_available",
            product.is_active and product.on_hand > product.reserved,
        )
        variety.save(update_fields=[f"{product.kind}_price", f"{product.kind}_available"])


class Migration(migrations.Migration):
    dependencies = [("inventory", "0001_initial")]

    operations = [migrations.RunPython(forward, backward)]
