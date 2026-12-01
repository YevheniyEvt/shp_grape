from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class ContentConfig(AppConfig):
    name = "apps.content"
    label = "content"
    verbose_name = _("Content")

    def ready(self) -> None:
        from apps.core import revalidation

        tracked = [m for m in self.get_models() if not m.__name__.startswith("Historical")]
        revalidation.connect(tracked, revalidation.CONTENT)
