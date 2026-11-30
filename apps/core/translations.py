"""
Translation completeness: the gettext catalogs and the translated database content.

- `catalog_problems()` finds untranslated and fuzzy entries in the Ukrainian `.po` files
  (English catalogs are the msgids themselves and need no translation).
- `missing_db_translations()` finds objects that have a Ukrainian value but no translation
  in another site language (django-modeltranslation stores those as empty or NULL).
"""

from dataclasses import dataclass, field
from pathlib import Path

import polib
from django.conf import settings
from django.db.models import Q
from modeltranslation.translator import translator

DOMAINS = ("django", "djangojs")
# Computed from other fields, not translated by people.
SKIPPED_FIELDS = frozenset({"first_letter"})
EXAMPLES = 5


@dataclass
class CatalogProblems:
    path: Path
    untranslated: list[str] = field(default_factory=list)
    fuzzy: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.untranslated and not self.fuzzy


def catalog_problems(
    locale_dir: Path | None = None, languages: tuple[str, ...] | None = None
) -> list[CatalogProblems]:
    """Untranslated and fuzzy entries of every `.po` file of `languages` (default: uk)."""
    locale_dir = locale_dir or Path(settings.LOCALE_PATHS[0])
    languages = languages or (settings.LANGUAGE_CODE,)
    result = []
    for language in languages:
        for domain in DOMAINS:
            path = locale_dir / language / "LC_MESSAGES" / f"{domain}.po"
            if not path.exists():
                continue
            catalog = polib.pofile(str(path))
            result.append(
                CatalogProblems(
                    path=path,
                    untranslated=[e.msgid for e in catalog.untranslated_entries()],
                    fuzzy=[e.msgid for e in catalog.fuzzy_entries()],
                )
            )
    return result


@dataclass(frozen=True)
class MissingTranslation:
    model: str
    field: str
    language: str
    count: int
    examples: tuple[str, ...]


def _empty(name: str) -> Q:
    return Q(**{f"{name}__isnull": True}) | Q(**{name: ""})


def missing_db_translations() -> list[MissingTranslation]:
    """Per model, field and language: objects with a Ukrainian value but no translation."""
    default = settings.LANGUAGE_CODE
    others = [code for code, _name in settings.LANGUAGES if code != default]
    result = []
    for model in translator.get_registered_models(abstract=False):
        fields = sorted(translator.get_options_for_model(model).get_field_names())
        for name in fields:
            if name in SKIPPED_FIELDS:
                continue
            for language in others:
                queryset = model._default_manager.exclude(_empty(f"{name}_{default}")).filter(
                    _empty(f"{name}_{language}")
                )
                count = queryset.count()
                if not count:
                    continue
                key = "slug" if hasattr(model, "slug") else "pk"
                examples = tuple(
                    str(value)
                    for value in queryset.order_by("pk").values_list(key, flat=True)[:EXAMPLES]
                )
                result.append(MissingTranslation(model.__name__, name, language, count, examples))
    return result
