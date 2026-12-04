"""
Models of the inventory app: what is sold for each variety and how much of it is in stock.

A product is a (variety, kind) pair. Its stock is kept in two counters, `on_hand` (physically
present) and `reserved` (promised to placed orders); every change of them is also written to
`StockMovement`, so the counters always equal the sum of the journal. The counters are changed
only by `apps.inventory.services`, which locks the product row first.
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import TimeStampedModel

# Below or at this number of available units the site says "N left" and the admin warns.
DEFAULT_LOW_STOCK_THRESHOLD = 5


class ProductKind(models.TextChoices):
    """What is sold for a variety."""

    CUTTING = "cutting", _("cutting")
    SAPLING = "sapling", _("sapling")
    GRAPES = "grapes", _("grapes")


class Unit(models.TextChoices):
    """The unit a product is counted and priced in; it follows from the kind."""

    PIECE = "pcs", _("pcs")
    KILOGRAM = "kg", _("kg")


def unit_of(kind: str) -> Unit:
    return Unit.KILOGRAM if kind == ProductKind.GRAPES else Unit.PIECE


class ProductQuerySet(models.QuerySet):
    def active(self) -> ProductQuerySet:
        return self.filter(is_active=True)

    def in_stock(self) -> ProductQuerySet:
        return self.active().filter(on_hand__gt=F("reserved"))

    def low_stock(self) -> ProductQuerySet:
        return self.active().filter(on_hand__lte=F("reserved") + F("low_stock_threshold"))


class Product(TimeStampedModel):
    """A kind of goods sold for a variety, with its price and stock."""

    variety = models.ForeignKey(
        "catalog.Variety",
        verbose_name=_("variety"),
        on_delete=models.CASCADE,
        related_name="products",
    )
    kind = models.CharField(_("type"), max_length=16, choices=ProductKind.choices)
    price = models.DecimalField(
        _("price, UAH"),
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)],
        help_text=_("Per piece, or per kilogram for grapes."),
    )
    is_active = models.BooleanField(
        _("on sale"), default=True, help_text=_("Inactive products are not shown on the site.")
    )
    on_hand = models.PositiveIntegerField(
        _("on hand"), default=0, editable=False, help_text=_("Physically in stock.")
    )
    reserved = models.PositiveIntegerField(
        _("reserved"), default=0, editable=False, help_text=_("Promised to placed orders.")
    )
    low_stock_threshold = models.PositiveIntegerField(
        _("low stock threshold"),
        default=DEFAULT_LOW_STOCK_THRESHOLD,
        help_text=_('At or below this number the site shows "N left" and the admin warns.'),
    )

    objects = ProductQuerySet.as_manager()

    class Meta:
        verbose_name = _("product")
        verbose_name_plural = _("products")
        ordering = ["variety__slug", "kind"]
        constraints = [
            models.UniqueConstraint(fields=["variety", "kind"], name="inventory_product_unique"),
            models.CheckConstraint(
                condition=Q(reserved__lte=F("on_hand")), name="inventory_reserved_lte_on_hand"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.variety} ({self.get_kind_display()})"

    @property
    def unit(self) -> Unit:
        return unit_of(self.kind)

    def get_unit_display(self) -> str:
        return str(self.unit.label)

    @property
    def available(self) -> int:
        return self.on_hand - self.reserved

    @property
    def is_low(self) -> bool:
        return self.available <= self.low_stock_threshold


class StockMovement(models.Model):
    """
    One change of a product's stock.

    `on_hand_delta` and `reserved_delta` are what the movement added to the counters (negative
    for decreases), so the counters are the sums of the journal.
    """

    class Type(models.TextChoices):
        RECEIPT = "receipt", _("receipt")
        RESERVE = "reserve", _("reserve")
        RELEASE = "release", _("release of a reserve")
        SHIPMENT = "shipment", _("shipment")
        RETURN = "return", _("return")
        WRITE_OFF = "write_off", _("write-off")
        COUNT = "count", _("stocktaking")

    product = models.ForeignKey(
        Product, verbose_name=_("product"), on_delete=models.CASCADE, related_name="movements"
    )
    type = models.CharField(_("type"), max_length=16, choices=Type.choices)
    on_hand_delta = models.IntegerField(_("on hand change"), default=0)
    reserved_delta = models.IntegerField(_("reserved change"), default=0)
    order = models.ForeignKey(
        "orders.Order",
        verbose_name=_("order"),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="stock_movements",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name=_("user"),
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    comment = models.CharField(_("comment"), max_length=200, blank=True)
    created_at = models.DateTimeField(_("created at"), default=timezone.now, db_index=True)

    class Meta:
        verbose_name = _("stock movement")
        verbose_name_plural = _("stock movements")
        ordering = ["-created_at", "-pk"]

    def __str__(self) -> str:
        return f"{self.get_type_display()}: {self.product}"


class SalesWindowQuerySet(models.QuerySet):
    def open_on(self, day) -> SalesWindowQuerySet:
        return self.filter(opens_on__lte=day, closes_on__gte=day)

    def current_and_upcoming(self, day) -> SalesWindowQuerySet:
        return self.filter(closes_on__gte=day).order_by("opens_on", "pk")


class SalesWindow(models.Model):
    """
    A period when a kind of products is sold.

    A kind with at least one window is sold only inside its windows; a kind without windows is
    sold all year.
    """

    kind = models.CharField(_("type"), max_length=16, choices=ProductKind.choices)
    opens_on = models.DateField(_("opens on"))
    closes_on = models.DateField(_("closes on"), help_text=_("The last day of sales."))
    banner = models.CharField(
        _("banner text"),
        max_length=300,
        blank=True,
        help_text=_("Shown on the site while the window is open or upcoming."),
    )

    objects = SalesWindowQuerySet.as_manager()

    class Meta:
        verbose_name = _("sales window")
        verbose_name_plural = _("sales windows")
        ordering = ["opens_on", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(closes_on__gte=F("opens_on")), name="inventory_window_dates"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_kind_display()}: {self.opens_on:%d.%m.%Y}–{self.closes_on:%d.%m.%Y}"

    def clean(self) -> None:
        if self.opens_on and self.closes_on and self.closes_on < self.opens_on:
            raise ValidationError({"closes_on": _("The window cannot close before it opens.")})


class StockNotification(models.Model):
    """A request to email the customer when a product is back in stock."""

    product = models.ForeignKey(
        Product, verbose_name=_("product"), on_delete=models.CASCADE, related_name="notifications"
    )
    email = models.EmailField(_("email"))
    language = models.CharField(
        _("language"), max_length=8, choices=settings.LANGUAGES, default=settings.LANGUAGE_CODE
    )
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    notified_at = models.DateTimeField(_("notified at"), null=True, blank=True, db_index=True)

    class Meta:
        verbose_name = _("back-in-stock request")
        verbose_name_plural = _("back-in-stock requests")
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "email"],
                condition=Q(notified_at__isnull=True),
                name="inventory_notification_unique_pending",
            ),
        ]

    def __str__(self) -> str:
        return str(self.product)
