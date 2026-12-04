"""django-modeltranslation registration of the inventory models."""

from modeltranslation.translator import TranslationOptions, register

from apps.inventory.models import SalesWindow


@register(SalesWindow)
class SalesWindowTranslationOptions(TranslationOptions):
    fields = ("banner",)
