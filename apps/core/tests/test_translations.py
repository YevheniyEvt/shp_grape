import io

import polib
import pytest
from django.core.management import CommandError, call_command

from apps.catalog.tests.factories import VarietyFactory
from apps.core import translations
from apps.core.translations import catalog_problems, missing_db_translations

pytestmark = pytest.mark.django_db


def write_po(path, entries):
    path.parent.mkdir(parents=True, exist_ok=True)
    catalog = polib.POFile()
    for msgid, msgstr, fuzzy in entries:
        entry = polib.POEntry(msgid=msgid, msgstr=msgstr)
        if fuzzy:
            entry.flags.append("fuzzy")
        catalog.append(entry)
    catalog.save(str(path))


def test_project_catalogs_are_complete():
    assert all(item.ok for item in catalog_problems())


def test_catalog_problems_finds_untranslated_and_fuzzy(tmp_path):
    write_po(
        tmp_path / "uk/LC_MESSAGES/django.po",
        [("Cart", "Кошик", False), ("Order", "", False), ("Total", "Разом", True)],
    )
    write_po(tmp_path / "uk/LC_MESSAGES/djangojs.po", [("Send", "Надіслати", False)])

    django_po, js_po = catalog_problems(tmp_path, ("uk",))

    assert django_po.untranslated == ["Order"]
    assert django_po.fuzzy == ["Total"]
    assert not django_po.ok
    assert js_po.ok
    assert catalog_problems(tmp_path, ("de",)) == []


def test_missing_db_translations():
    VarietyFactory(slug="full", name_uk="Повний", name_en="Full")
    VarietyFactory(slug="no-en", name_uk="Без англійської", name_en=None)
    VarietyFactory(slug="empty-en", name_uk="Порожня", name_en="")

    [name] = [item for item in missing_db_translations() if item.field == "name"]

    assert (name.model, name.language, name.count) == ("Variety", "en", 2)
    assert name.examples == ("no-en", "empty-en")
    # Computed fields are not reported.
    assert not [item for item in missing_db_translations() if item.field == "first_letter"]


def test_command_reports_and_checks(monkeypatch):
    out = io.StringIO()
    call_command("translation_report", stdout=out)
    assert "Catalogs: complete." in out.getvalue()
    assert "Database content: fully translated." in out.getvalue()

    VarietyFactory.create_batch(7, name_en="")
    out = io.StringIO()
    call_command("translation_report", "--check", stdout=out)
    assert "Variety.name [en]: 7 missing" in out.getvalue()
    assert "…)" in out.getvalue()

    problem = translations.CatalogProblems(path="uk/django.po", untranslated=["A"], fuzzy=["B"])
    monkeypatch.setattr(
        "apps.core.management.commands.translation_report.catalog_problems", lambda: [problem]
    )
    out = io.StringIO()
    call_command("translation_report", "--no-db", stdout=out)
    assert "untranslated: A" in out.getvalue()
    assert "fuzzy: B" in out.getvalue()
    assert "Database content" not in out.getvalue()
    with pytest.raises(CommandError):
        call_command("translation_report", "--check", "--no-db", stdout=io.StringIO())
