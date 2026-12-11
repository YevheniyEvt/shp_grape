"""Fill the database with demo data: varieties with stock, content, orders and an admin."""

import os
from pathlib import Path

from django.core.management.base import BaseCommand, CommandParser

from apps.catalog import demo as catalog_demo
from apps.content import demo as content_demo
from apps.core.services import ensure_manager, ensure_superuser
from apps.inventory import demo as inventory_demo
from apps.notifications import demo as notifications_demo
from apps.orders import demo as orders_demo


class Command(BaseCommand):
    help = (
        "Create demo data (idempotent by slug: existing objects are left untouched). "
        "Own photos are taken from fixtures/demo/photos/<variety-slug>/, otherwise placeholders "
        "are drawn."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete the demo objects first and create them again.",
        )
        parser.add_argument(
            "--photos-dir",
            type=Path,
            default=catalog_demo.PHOTOS_DIR,
            help="Folder with own demo photos, one subfolder per variety slug.",
        )

    def handle(self, *args, reset: bool, photos_dir: Path, **options) -> None:
        if reset:
            # Orders first: they give their reserves back before the products go.
            self.stdout.write(
                f"Deleted demo orders and requests: {orders_demo.delete_demo_orders()}"
            )
            deleted = catalog_demo.delete_demo_varieties()
            self.stdout.write(f"Deleted demo varieties: {deleted}")
            self.stdout.write(f"Deleted demo content objects: {content_demo.delete_demo_content()}")
            self.stdout.write(
                f"Deleted demo sales windows: {inventory_demo.delete_demo_sales_windows()}"
            )

        report = catalog_demo.seed_varieties(photos_dir)
        self.stdout.write(
            self.style.SUCCESS(
                f"Varieties created: {len(report.created)}, photos: {report.photos}; "
                f"already present: {len(report.skipped)}"
            )
        )
        if inventory_demo.seed_sales_windows():
            self.stdout.write(self.style.SUCCESS("Grape sales window created"))
        content = content_demo.seed_content()
        self.stdout.write(self.style.SUCCESS(f"Content objects created: {len(content.created)}"))
        if recipient := notifications_demo.seed_recipient():
            self.stdout.write(self.style.SUCCESS(f"Notification recipient created: {recipient}"))
        orders = orders_demo.seed_orders()
        self.stdout.write(self.style.SUCCESS(f"Orders and requests created: {len(orders)}"))
        self._ensure_superuser()
        self._ensure_manager()

    def _ensure_superuser(self) -> None:
        username = os.environ.get("DJANGO_SUPERUSER_USERNAME", "")
        password = os.environ.get("DJANGO_SUPERUSER_PASSWORD", "")
        if not username or not password:
            self.stdout.write("Superuser skipped: set DJANGO_SUPERUSER_USERNAME and _PASSWORD.")
            return
        email = os.environ.get("DJANGO_SUPERUSER_EMAIL", "")
        if ensure_superuser(username, email, password):
            self.stdout.write(self.style.SUCCESS(f"Superuser created: {username}"))
        else:
            self.stdout.write(f"Superuser already exists: {username}")

    def _ensure_manager(self) -> None:
        # No default password: the demo is reachable from the internet after the deploy.
        username = os.environ.get("DEMO_MANAGER_USERNAME", "")
        password = os.environ.get("DEMO_MANAGER_PASSWORD", "")
        if username and password and ensure_manager(username, password):
            self.stdout.write(self.style.SUCCESS(f"Manager created: {username}"))
