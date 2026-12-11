"""Back-in-stock emails, the sales windows API and back-in-stock requests from the site."""

from datetime import date, timedelta

import pytest
from django.core import mail
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from apps.catalog.tests.factories import VarietyFactory
from apps.inventory import emails, services
from apps.inventory.models import StockNotification
from apps.inventory.tests.factories import (
    ProductFactory,
    SalesWindowFactory,
    StockNotificationFactory,
    add_product,
)
from apps.notifications.models import MailSettings

pytestmark = pytest.mark.django_db

NOTIFY_URL = reverse("catalog:notify")
WINDOWS_URL = reverse("catalog:sales-windows")


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


def test_back_in_stock_email_in_the_customer_language(settings, django_capture_on_commit_callbacks):
    settings.FRONTEND_URL = "https://site.test"
    product = add_product(
        VarietyFactory(slug="rubin", name_uk="Рубін", name_en="Ruby"), "sapling", 10
    )
    StockNotificationFactory(product=product, email="uk@example.com", language="uk")
    StockNotificationFactory(product=product, email="en@example.com", language="en")
    answered = StockNotificationFactory(product=product, notified_at=timezone.now())

    with django_capture_on_commit_callbacks(execute=True):
        services.receive(product, 2)

    by_recipient = {message.to[0]: message for message in mail.outbox}
    assert set(by_recipient) == {"uk@example.com", "en@example.com"}
    english = by_recipient["en@example.com"]
    assert english.subject == "Ruby is back in stock"
    assert "https://site.test/en/catalog/rubin" in english.body
    assert "https://site.test/catalog/rubin" in by_recipient["uk@example.com"].body
    assert "Рубін" in by_recipient["uk@example.com"].subject
    assert not StockNotification.objects.filter(notified_at__isnull=True).exists()
    answered.refresh_from_db()
    # Sent once: the next receipt has nobody to notify.
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        services.write_off(product, 2)
        services.receive(product, 1)
    assert mail.outbox == []


def test_no_email_when_the_stock_is_gone_again_or_the_product_is_hidden():
    product = ProductFactory()
    StockNotificationFactory(product=product)
    assert emails.send_back_in_stock(product.pk) == 0
    product.on_hand = 3
    product.is_active = False
    product.save()
    assert emails.send_back_in_stock(product.pk) == 0
    assert emails.send_back_in_stock(0) == 0
    assert mail.outbox == []


def test_requests_wait_while_back_in_stock_emails_are_off():
    product = add_product(VarietyFactory(), "cutting", 10, stock=1)
    StockNotificationFactory(product=product)
    MailSettings.objects.update_or_create(pk=1, defaults={"customer_back_in_stock": False})

    assert emails.send_back_in_stock(product.pk) == 0
    assert StockNotification.objects.get().notified_at is None
    assert mail.outbox == []


def test_sales_windows_api(api_client):
    today = timezone.localdate()
    SalesWindowFactory(opens_on=today - timedelta(days=60), closes_on=today - timedelta(days=1))
    SalesWindowFactory(
        opens_on=today, closes_on=today + timedelta(days=5), banner_uk="Зараз", banner_en="Now"
    )
    SalesWindowFactory(opens_on=today + timedelta(days=30), closes_on=today + timedelta(days=40))

    response = api_client.get(WINDOWS_URL, HTTP_ACCEPT_LANGUAGE="en")

    assert response.status_code == 200
    data = response.json()
    assert [window["is_open"] for window in data] == [True, False]
    assert data[0]["banner"] == "Now"
    assert data[0]["opens_on"] == today.isoformat()
    assert data[1]["banner"] == "Виноград уже продається"  # falls back to Ukrainian


def test_notify_request_is_saved_in_the_site_language(api_client):
    product = add_product(VarietyFactory(slug="rubin"), "sapling", 10)
    data = {"variety": "rubin", "kind": "sapling", "email": "Buyer@Example.com"}

    response = api_client.post(NOTIFY_URL, data, format="json", HTTP_ACCEPT_LANGUAGE="en")
    again = api_client.post(NOTIFY_URL, data, format="json")

    assert (response.status_code, again.status_code) == (201, 201)
    request = StockNotification.objects.get()
    assert (request.product, request.email, request.language) == (
        product,
        "buyer@example.com",
        "en",
    )


@pytest.mark.parametrize(
    "data",
    [
        {"variety": "rubin", "kind": "grapes", "email": "a@example.com"},
        {"variety": "hidden", "kind": "sapling", "email": "a@example.com"},
        {"variety": "rubin", "kind": "sapling", "email": "not-an-email"},
        {"variety": "rubin", "kind": "wine", "email": "a@example.com"},
        {"variety": "rubin", "kind": "sapling", "email": "a@example.com", "website": "spam"},
    ],
)
def test_notify_rejects_bad_requests(api_client, data):
    add_product(VarietyFactory(slug="rubin"), "sapling", 10)
    add_product(VarietyFactory(slug="hidden", is_published=False), "sapling", 10)
    response = api_client.post(NOTIFY_URL, data, format="json")
    assert response.status_code == 400
    assert not StockNotification.objects.exists()


def test_notify_is_throttled(api_client, settings):
    add_product(VarietyFactory(slug="rubin"), "sapling", 10)
    statuses = {
        api_client.post(
            NOTIFY_URL,
            {"variety": "rubin", "kind": "sapling", "email": f"b{n}@example.com"},
            format="json",
        ).status_code
        for n in range(12)
    }
    assert 429 in statuses


def test_variety_page_shows_products_and_season(api_client):
    variety = VarietyFactory(slug="rubin")
    add_product(variety, "cutting", 30, stock=2)
    add_product(variety, "grapes", 80, stock=40)
    SalesWindowFactory(kind="grapes", opens_on=date(2020, 8, 1), closes_on=date(2020, 10, 31))

    response = api_client.get(reverse("catalog:variety-detail", kwargs={"slug": "rubin"}))

    products = response.json()["products"]
    assert [(p["kind"], p["unit"], p["orderable"], p["reason"]) for p in products] == [
        ("cutting", "pcs", True, None),
        ("grapes", "kg", False, "out_of_season"),
    ]
    assert products[0]["stock_left"] == 2
