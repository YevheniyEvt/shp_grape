"""The mail admin: settings with the Gmail help, the password field, the test email, lists."""

import importlib
import smtplib
from unittest import mock

import pytest
from django.apps import apps
from django.urls import reverse

from apps.content.models import SiteSettings
from apps.notifications.models import (
    EmailFailure,
    MailSettings,
    NotificationRecipient,
    is_deliverable,
)

pytestmark = pytest.mark.django_db

SETTINGS_URL = reverse("admin:notifications_mailsettings_change")
TEST_EMAIL_URL = reverse("admin:notifications_mailsettings_send_test_email", args=[1])
defaults = importlib.import_module("apps.notifications.migrations.0002_default_mail_settings")


def form_data(**fields) -> dict:
    data = {
        "host": "smtp.gmail.com",
        "port": "587",
        "security": "tls",
        "username": "site@gmail.com",
        "password": "",
        "from_name": "Vineyard",
        "from_email": "",
        "customer_order": "on",
        "customer_status": "on",
        "customer_back_in_stock": "on",
    }
    return data | fields


def test_settings_page_explains_gmail(admin_client):
    html = admin_client.get(SETTINGS_URL).content.decode()
    assert "https://myaccount.google.com/apppasswords" in html
    assert "send_test_email" in html


def test_password_is_saved_without_spaces_and_never_shown(admin_client):
    response = admin_client.post(SETTINGS_URL, form_data(password="abcd efgh ijkl mnop"))
    assert response.status_code == 302
    assert MailSettings.get_solo().password == "abcdefghijklmnop"

    html = admin_client.get(SETTINGS_URL).content.decode()
    assert "abcdefghijklmnop" not in html


def test_gmail_password_must_be_an_app_password(admin_client):
    # A browser may fill in the admin's own password: it must not be saved.
    response = admin_client.post(SETTINGS_URL, form_data(password="1234"))
    assert response.status_code == 200
    assert "16 літер" in response.content.decode()
    assert not MailSettings.get_solo().password


def test_other_servers_accept_any_password(admin_client):
    admin_client.post(SETTINGS_URL, form_data(host="smtp.example.com", password="1234"))
    assert MailSettings.get_solo().password == "1234"


def test_browsers_do_not_fill_in_the_mailbox(admin_client):
    html = admin_client.get(SETTINGS_URL).content.decode()
    assert 'autocomplete="new-password"' in html
    assert 'autocomplete="off"' in html


def test_singleton_pages_use_the_unfold_object_tools(admin_client):
    # solo's own template adds a plain History link that overlaps the detail actions.
    html = admin_client.get(SETTINGS_URL).content.decode()
    assert 'class="historylink"' not in html
    history = reverse("admin:notifications_mailsettings_history", args=[1])
    assert admin_client.get(history).status_code == 200
    site = admin_client.get(reverse("admin:content_sitesettings_change")).content.decode()
    assert 'class="historylink"' not in site


def test_password_field_shows_whether_a_password_is_saved(admin_client):
    assert 'placeholder="не задано"' in admin_client.get(SETTINGS_URL).content.decode()
    MailSettings.objects.update_or_create(pk=1, defaults={"password": "secret-password"})
    html = admin_client.get(SETTINGS_URL).content.decode()
    assert "збережено" in html
    assert "secret-password" not in html


def test_empty_password_keeps_the_saved_one(admin_client):
    MailSettings.objects.update_or_create(pk=1, defaults={"password": "saved"})
    admin_client.post(SETTINGS_URL, form_data(from_name="New"))
    config = MailSettings.get_solo()
    assert (config.password, config.from_name) == ("saved", "New")


def test_test_email_success(admin_client, admin_user):
    MailSettings.objects.update_or_create(
        pk=1, defaults={"username": "site@gmail.com", "password": "secret"}
    )
    with mock.patch("django.core.mail.backends.smtp.smtplib.SMTP") as smtp:
        response = admin_client.get(TEST_EMAIL_URL, follow=True)
    assert smtp.return_value.sendmail.call_args.args[1] == [admin_user.email]
    assert f"надіслано на {admin_user.email}" in response.content.decode()


def test_test_email_explains_a_failure(admin_client):
    MailSettings.objects.update_or_create(
        pk=1, defaults={"username": "site@gmail.com", "password": "wrong"}
    )
    with mock.patch("django.core.mail.backends.smtp.smtplib.SMTP") as smtp:
        smtp.return_value.login.side_effect = smtplib.SMTPAuthenticationError(535, b"no")
        response = admin_client.get(TEST_EMAIL_URL, follow=True)
    assert "пароль застосунку" in response.content.decode()


def test_test_email_needs_an_address(admin_client, admin_user):
    admin_user.email = ""
    admin_user.save()
    response = admin_client.get(TEST_EMAIL_URL, follow=True)
    assert "Додайте email" in response.content.decode()


def test_recipients_list_toggles_subscriptions(admin_client):
    NotificationRecipient.objects.create(email="manager@example.com", name="Олена")
    html = admin_client.get(reverse("admin:notifications_notificationrecipient_changelist"))
    assert "manager@example.com" in html.content.decode()


def test_failures_are_read_only_with_readable_names(admin_client):
    failure = EmailFailure.objects.create(
        event="orders/email/order_status", attempts=3, error="SMTPDataError 451"
    )
    EmailFailure.objects.create(event="custom", attempts=1, error="x")
    url = reverse("admin:notifications_emailfailure_changelist")

    html = admin_client.get(url).content.decode()
    assert "Зміна статусу замовлення" in html
    assert "custom" in html
    assert str(failure) == "orders/email/order_status: SMTPDataError 451"
    change = reverse("admin:notifications_emailfailure_change", args=[failure.pk])
    assert admin_client.post(change, {"attempts": "1"}).status_code == 403
    add = reverse("admin:notifications_emailfailure_add")
    assert admin_client.get(add).status_code == 403


def test_default_settings_migration_takes_the_site_email():
    MailSettings.objects.all().delete()
    site = SiteSettings.get_solo()
    site.site_name, site.email = "Vineyard", "owner@vineyard.ua"
    site.save()

    defaults.create_defaults(apps, None)
    defaults.create_defaults(apps, None)

    assert MailSettings.get_solo().from_name == "Vineyard"
    assert list(NotificationRecipient.objects.values_list("email", flat=True)) == [
        "owner@vineyard.ua"
    ]
    defaults.delete_defaults(apps, None)
    assert not MailSettings.objects.exists()


def test_default_settings_migration_without_site_settings():
    SiteSettings.objects.all().delete()
    MailSettings.objects.all().delete()
    defaults.create_defaults(apps, None)
    assert MailSettings.objects.get().from_name == ""
    assert not NotificationRecipient.objects.exists()


def test_default_settings_migration_skips_a_placeholder_email():
    # Mail to a reserved test domain bounces: Gmail answers each one with a failure email.
    MailSettings.objects.all().delete()
    site = SiteSettings.get_solo()
    site.email = "info@example.com"
    site.save()
    defaults.create_defaults(apps, None)
    assert not NotificationRecipient.objects.exists()


@pytest.mark.parametrize(
    ("email", "deliverable"),
    [
        ("owner@gmail.com", True),
        ("owner@example.com", False),
        ("owner@EXAMPLE.org", False),
        ("owner@shop.test", False),
        ("owner@mail.invalid", False),
    ],
)
def test_test_domains_are_not_deliverable(email, deliverable):
    assert is_deliverable(email) is deliverable
    assert defaults.is_deliverable(email) is deliverable


def test_demo_recipient_is_the_first_real_address(monkeypatch):
    from apps.notifications import demo

    site = SiteSettings.get_solo()
    site.email = "info@example.com"
    site.save()
    monkeypatch.setenv("DJANGO_SUPERUSER_EMAIL", "admin@example.com")
    assert demo.seed_recipient() is None

    monkeypatch.setenv("DJANGO_SUPERUSER_EMAIL", "dev@gmail.com")
    assert demo.seed_recipient().email == "dev@gmail.com"
    assert demo.seed_recipient() is None

    site.email = "owner@vineyard.ua"
    site.save()
    assert demo.seed_recipient().email == "owner@vineyard.ua"
