"""Report incomplete translations: gettext catalogs (fails with --check) and database content."""

from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.core.translations import catalog_problems, missing_db_translations


class Command(BaseCommand):
    help = (
        "Check that the Ukrainian .po catalogs have no untranslated or fuzzy entries and list "
        "database objects that lack an English translation."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--check",
            action="store_true",
            help="Exit with an error when a catalog is incomplete (for CI).",
        )
        parser.add_argument(
            "--no-db", action="store_true", help="Skip the database content report."
        )

    def handle(self, *args, check: bool, no_db: bool, **options) -> None:
        problems = [item for item in catalog_problems() if not item.ok]
        for item in problems:
            self.stdout.write(self.style.ERROR(f"{item.path}:"))
            for msgid in item.untranslated:
                self.stdout.write(f"  untranslated: {msgid}")
            for msgid in item.fuzzy:
                self.stdout.write(f"  fuzzy: {msgid}")
        if not problems:
            self.stdout.write(self.style.SUCCESS("Catalogs: complete."))

        if not no_db:
            missing = missing_db_translations()
            if not missing:
                self.stdout.write(self.style.SUCCESS("Database content: fully translated."))
            for item in missing:
                examples = ", ".join(item.examples)
                more = "…" if item.count > len(item.examples) else ""
                self.stdout.write(
                    f"{item.model}.{item.field} [{item.language}]: {item.count} missing "
                    f"({examples}{more})"
                )

        if check and problems:
            raise CommandError("Translation catalogs are incomplete.")
