"""Emails to the customer when the order is confirmed, shipped or cancelled."""

import pytest
from django.core import mail
from django.urls import reverse

from apps.catalog.tests.test_admin import form_data
from apps.notifications.models import MailSettings
from apps.orders import services
from apps.orders.models import Order
from apps.orders.tests.factories import OrderFactory, OrderItemFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def order():
    order = OrderFactory(number="261204-0001", language="en", email="john@example.com")
    OrderItemFactory(order=order, variety_name="Ruby", quantity=2, unit_price="30.00")
    return order


def mark(order: Order, status: str, capture) -> None:
    with capture(execute=True):
        services.set_status(Order.objects.filter(pk=order.pk), status)


@pytest.mark.parametrize(
    ("status", "subject", "text"),
    [
        ("confirmed", "Order 261204-0001: confirmed", "is confirmed"),
        ("shipped", "Order 261204-0001: shipped", "has been shipped"),
        ("cancelled", "Order 261204-0001: cancelled", "has been cancelled"),
    ],
)
def test_status_email_in_the_order_language(
    order, status, subject, text, django_capture_on_commit_callbacks
):
    mark(order, status, django_capture_on_commit_callbacks)

    (message,) = mail.outbox
    assert message.to == ["john@example.com"]
    assert message.subject == subject
    assert text in message.body
    assert "Ruby" in message.body
    assert text in message.alternatives[0].content


def test_no_email_for_done_or_without_address(order, django_capture_on_commit_callbacks):
    mark(order, Order.Status.DONE, django_capture_on_commit_callbacks)
    no_email = OrderFactory(email="")
    mark(no_email, Order.Status.CONFIRMED, django_capture_on_commit_callbacks)
    assert mail.outbox == []


def test_no_email_when_status_emails_are_off(order, django_capture_on_commit_callbacks):
    MailSettings.objects.update_or_create(pk=1, defaults={"customer_status": False})
    mark(order, Order.Status.CONFIRMED, django_capture_on_commit_callbacks)
    assert mail.outbox == []


def test_ukrainian_customer_gets_a_ukrainian_email(django_capture_on_commit_callbacks):
    order = OrderFactory(number="261204-0002", language="uk", email="ivan@example.com")
    mark(order, Order.Status.SHIPPED, django_capture_on_commit_callbacks)
    assert "відправлено" in mail.outbox[0].body


def test_order_form_status_change_emails_the_customer(
    admin_client, order, django_capture_on_commit_callbacks
):
    url = reverse("admin:orders_order_change", args=[order.pk])
    data = form_data(admin_client, url) | {"status": "confirmed"}
    with django_capture_on_commit_callbacks(execute=True):
        response = admin_client.post(url, data)
    assert response.status_code == 302
    assert [m.subject for m in mail.outbox] == ["Order 261204-0001: confirmed"]
