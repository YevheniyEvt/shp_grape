from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class InventoryConfig(AppConfig):
    name = "apps.inventory"
    label = "inventory"
    verbose_name = _("Inventory")

    def ready(self) -> None:
        from apps.core import revalidation
        from apps.inventory.models import Product, SalesWindow

        # Stock counters change through `update()` in services, which revalidate explicitly.
        revalidation.connect([Product, SalesWindow], revalidation.CATALOG)
