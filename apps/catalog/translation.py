"""django-modeltranslation registration of the catalog models, and the variety history."""

from django.conf import settings
from modeltranslation.translator import TranslationOptions, register
from simple_history import register as register_history

from apps.catalog.models import (
    BerryColor,
    GrowthVigor,
    PulpConsistency,
    RipeningPeriod,
    Taste,
    Variety,
    VarietyPhoto,
    VarietyVideo,
)


@register([RipeningPeriod, BerryColor, PulpConsistency, Taste, GrowthVigor])
class DictionaryTranslationOptions(TranslationOptions):
    fields = ("name",)
    required_languages = ("uk",)


@register(Variety)
class VarietyTranslationOptions(TranslationOptions):
    fields = ("name", "alt_names", "author", "description", "first_letter")
    required_languages = {"uk": ("name",)}


@register(VarietyPhoto)
class VarietyPhotoTranslationOptions(TranslationOptions):
    fields = ("alt",)


@register(VarietyVideo)
class VarietyVideoTranslationOptions(TranslationOptions):
    fields = ("title",)


# Registered here, not in the model: the per-language columns exist only after the translation
# registration. The untranslated names are accessors of the active language, so they are left out.
register_history(
    Variety,
    app="apps.catalog",
    excluded_fields=[
        *VarietyTranslationOptions.fields,
        *(f"first_letter_{code}" for code, _name in settings.LANGUAGES),
        "views_count",
        "created_at",
        "updated_at",
    ],
)
