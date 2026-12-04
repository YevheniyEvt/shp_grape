"""Demo sales window for grapes (`manage.py seed_demo`); the products come with the varieties."""

from datetime import date

from django.utils import timezone

from apps.inventory.models import ProductKind, SalesWindow

DEMO_BANNER_UK = "Свіжий виноград: прийом замовлень з 1 серпня до 31 жовтня."
DEMO_BANNER_EN = "Fresh grapes: orders are taken from 1 August to 31 October."


def grape_season(today: date | None = None) -> tuple[date, date]:
    """The nearest August–October that has not ended yet."""
    today = today or timezone.localdate()
    year = today.year if today <= date(today.year, 10, 31) else today.year + 1
    return date(year, 8, 1), date(year, 10, 31)


def seed_sales_windows(today: date | None = None) -> bool:
    """Create the demo grape window unless grapes already have one; True when created."""
    if SalesWindow.objects.filter(kind=ProductKind.GRAPES).exists():
        return False
    opens_on, closes_on = grape_season(today)
    SalesWindow.objects.create(
        kind=ProductKind.GRAPES,
        opens_on=opens_on,
        closes_on=closes_on,
        banner_uk=DEMO_BANNER_UK,
        banner_en=DEMO_BANNER_EN,
    )
    return True


def delete_demo_sales_windows() -> int:
    return SalesWindow.objects.filter(banner_uk=DEMO_BANNER_UK).delete()[0]
