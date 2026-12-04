"""Serializers of the inventory API: sales windows and back-in-stock requests."""

from django.utils import timezone
from rest_framework import serializers

from apps.catalog.selectors import published_varieties
from apps.inventory.models import Product, ProductKind, SalesWindow
from apps.orders.serializers import HoneypotMixin


class SalesWindowSerializer(serializers.ModelSerializer):
    is_open = serializers.SerializerMethodField()

    class Meta:
        model = SalesWindow
        fields = ["kind", "opens_on", "closes_on", "banner", "is_open"]

    def get_is_open(self, window: SalesWindow) -> bool:
        return window.opens_on <= timezone.localdate() <= window.closes_on


class StockNotificationCreateSerializer(HoneypotMixin, serializers.Serializer):
    variety = serializers.SlugField(help_text="Variety slug.")
    kind = serializers.ChoiceField(choices=ProductKind.choices)
    email = serializers.EmailField()

    def validate(self, attrs: dict) -> dict:
        attrs = super().validate(attrs)
        product = (
            Product.objects.active()
            .filter(variety__in=published_varieties(), variety__slug=attrs["variety"])
            .filter(kind=attrs["kind"])
            .first()
        )
        if product is None:
            raise serializers.ValidationError({"variety": "Unknown product."})
        attrs["product"] = product
        return attrs
