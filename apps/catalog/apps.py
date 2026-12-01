from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class CatalogConfig(AppConfig):
    name = "apps.catalog"
    label = "catalog"
    verbose_name = _("Catalog")

    def ready(self) -> None:
        from apps.core import revalidation

        tracked = [m for m in self.get_models() if not m.__name__.startswith("Historical")]
        revalidation.connect(tracked, revalidation.CATALOG)
