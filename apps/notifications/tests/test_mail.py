"""The mail backend, the encrypted password, error explanations, delivery with retries."""

import smtplib
import socket
import ssl
from datetime import timedelta
from unittest import mock

import pytest
from django.core import mail
from django.core.management import call_command
from django.db import connection
from django.tasks import task_backends
from django.test import override_settings
from django.utils import timezone

from apps.notifications import errors, services, tasks
from apps.notifications.models import (
    CustomerEvent,
    EmailFailure,
    MailSettings,
    NotificationRecipient,
    StaffEvent,
)

pytestmark = pytest.mark.django_db

MESSAGE = {"subject": "Hi", "body": "Text", "html": "<p>Text</p>", "to": ["a@example.com"]}
DUMMY_TASKS = {"default": {"BACKEND": "django.tasks.backends.dummy.DummyBackend"}}
DB_TASKS = {"default": {"BACKEND": "django_tasks_db.DatabaseBackend"}}
SITE_MAILERS = {
    "default": {
        "BACKEND": "apps.notifications.backend.SiteEmailBackend",
        "OPTIONS": {"fallback": "django.core.mail.backends.locmem.EmailBackend"},
    }
}


def configure(**fields) -> MailSettings:
    config = MailSettings.get_solo()
    values = {"username": "site@gmail.com", "password": "abcd efgh", "from_name": "Vineyard"}
    for name, value in (values | fields).items():
        setattr(config, name, value)
    config.save()
    return config


@pytest.fixture
def smtp():
    """The site backend (tests use locmem by default) and a fake SMTP server."""
    with (
        override_settings(MAILERS=SITE_MAILERS),
        mock.patch("django.core.mail.backends.smtp.smtplib.SMTP") as smtp_class,
    ):
        yield smtp_class


# Mail settings


def test_defaults_are_gmail_and_not_configured():
    config = MailSettings.get_solo()
    assert (config.host, config.port, config.security) == ("smtp.gmail.com", 587, "tls")
    assert not config.is_configured
    assert str(config) == "Налаштування пошти"


def test_password_is_encrypted_in_the_database():
    configure(password="secretapppass")
    with connection.cursor() as cursor:
        cursor.execute("SELECT password FROM notifications_mailsettings")
        raw = cursor.fetchone()[0]
    assert "secretapppass" not in raw
    assert MailSettings.get_solo().password == "secretapppass"


def test_sender_defaults_to_the_login():
    assert configure().sender == "Vineyard <site@gmail.com>"
    assert configure(from_email="shop@example.com", from_name="").sender == "shop@example.com"


def test_customer_email_switches():
    config = configure(customer_status=False)
    assert config.sends_to_customers(CustomerEvent.ORDER)
    assert not config.sends_to_customers(CustomerEvent.STATUS)
    assert config.sends_to_customers(CustomerEvent.BACK_IN_STOCK)


# Backend


def test_unconfigured_mail_goes_to_the_fallback(smtp):
    mail.EmailMessage("Subject", "Body", to=["a@example.com"]).send()
    assert len(mail.outbox) == 1
    smtp.assert_not_called()


def test_configured_mail_goes_through_smtp(smtp):
    configure()
    sent = mail.EmailMessage("Subject", "Body", to=["a@example.com"]).send()

    assert sent == 1
    assert mail.outbox == []
    assert smtp.call_args.args == ("smtp.gmail.com", 587)
    assert smtp.call_args.kwargs["timeout"] == 20
    server = smtp.return_value
    server.starttls.assert_called_once()
    server.login.assert_called_once_with("site@gmail.com", "abcd efgh")
    sender = server.sendmail.call_args.args[0]
    assert sender == "site@gmail.com"


def test_explicit_sender_is_kept(smtp):
    configure()
    mail.EmailMessage("S", "B", from_email="other@example.com", to=["a@example.com"]).send()
    assert smtp.return_value.sendmail.call_args.args[0] == "other@example.com"


@override_settings(MAILERS=SITE_MAILERS)
def test_ssl_uses_the_ssl_client():
    configure(security="ssl", port=465)
    with mock.patch("django.core.mail.backends.smtp.smtplib.SMTP_SSL") as smtp_ssl:
        mail.EmailMessage("S", "B", to=["a@example.com"]).send()
    assert smtp_ssl.call_args.args[:2] == ("smtp.gmail.com", 465)


def test_nothing_to_send():
    from apps.notifications.backend import SiteEmailBackend

    assert SiteEmailBackend(alias="default").send_messages([]) == 0


# Errors


@pytest.mark.parametrize(
    ("error", "words"),
    [
        (smtplib.SMTPAuthenticationError(535, b"bad"), "пароль застосунку"),
        (smtplib.SMTPRecipientsRefused({"a@example.com": (550, b"no")}), "адресу отримувача"),
        (smtplib.SMTPSenderRefused(550, b"no", "x@example.com"), "адресу відправника"),
        (ssl.SSLError("wrong version"), "587"),
        (smtplib.SMTPNotSupportedError("STARTTLS"), "587"),
        (socket.gaierror("no host"), "не знайдено"),
        (TimeoutError(), "Не вдається з'єднатися"),
        (ConnectionRefusedError(), "Не вдається з'єднатися"),
        (smtplib.SMTPServerDisconnected("closed"), "розірвав з'єднання"),
        (smtplib.SMTPDataError(451, b"later"), "Не вдалося надіслати"),
    ],
)
def test_errors_are_explained(error, words):
    assert words in errors.explain(error)


def test_technical_details_keep_no_addresses():
    error = smtplib.SMTPRecipientsRefused({"client@example.com": (550, b"unknown")})
    assert errors.technical(error) == "SMTPRecipientsRefused"
    assert "client@example.com" not in errors.describe(error)
    assert errors.technical(smtplib.SMTPAuthenticationError(535, b"x")) == (
        "SMTPAuthenticationError 535"
    )


# Delivery


def test_deliver_sends_text_and_html():
    tasks.deliver.call("event", MESSAGE | {"reply_to": ["r@example.com"]})
    message = mail.outbox[0]
    assert (message.subject, message.body, message.to) == ("Hi", "Text", ["a@example.com"])
    assert message.reply_to == ["r@example.com"]
    assert message.alternatives[0].content == "<p>Text</p>"


def test_deliver_without_html():
    tasks.deliver.call("event", MESSAGE | {"html": ""})
    assert mail.outbox[0].alternatives == []


@override_settings(TASKS=DUMMY_TASKS)
def test_temporary_failure_is_retried_later():
    backend = task_backends["default"]
    backend.clear()
    with mock.patch.object(tasks.EmailMultiAlternatives, "send", side_effect=TimeoutError()):
        tasks.deliver.call("event", MESSAGE)

    (retry,) = backend.results
    assert retry.args == ["event", MESSAGE, 2]
    assert retry.task.run_after > timezone.now() + timedelta(seconds=50)
    assert not EmailFailure.objects.exists()


@override_settings(TASKS=DUMMY_TASKS)
def test_last_attempt_is_recorded():
    task_backends["default"].clear()
    with mock.patch.object(tasks.EmailMultiAlternatives, "send", side_effect=TimeoutError()):
        tasks.deliver.call("event", MESSAGE, tasks.MAX_ATTEMPTS)

    assert task_backends["default"].results == []
    failure = EmailFailure.objects.get()
    assert (failure.event, failure.attempts) == ("event", 3)
    assert "TimeoutError" in failure.error


@override_settings(TASKS=DUMMY_TASKS)
def test_wrong_password_is_not_retried(caplog):
    task_backends["default"].clear()
    error = smtplib.SMTPAuthenticationError(535, b"a@example.com rejected")
    with mock.patch.object(tasks.EmailMultiAlternatives, "send", side_effect=error):
        tasks.deliver.call("event", MESSAGE)

    assert task_backends["default"].results == []
    assert EmailFailure.objects.get().attempts == 1
    assert "SMTPAuthenticationError 535" in caplog.text
    assert "a@example.com" not in caplog.text


def test_retry_pauses_grow():
    assert tasks.retry_pause(1) == timedelta(minutes=1)
    assert tasks.retry_pause(2) == timedelta(minutes=5)


@override_settings(TASKS=DB_TASKS)
def test_database_queue_and_worker_deliver_the_email():
    """
    The production setup: the email waits in PostgreSQL until the worker sends it.

    The worker runs inside the test transaction: a transactional test would flush the rows of
    data migrations (dictionaries, site settings, roles) for the next tests on the reused database.
    So the worker must not close the connection that holds the transaction.
    """
    tasks.deliver.enqueue("event", MESSAGE)
    assert mail.outbox == []

    worker = "django_tasks_db.management.commands.db_worker.close_old_connections"
    with mock.patch(worker):
        call_command("db_worker", "--batch", "--no-startup-delay", "--interval", "0")

    assert [m.subject for m in mail.outbox] == ["Hi"]


# Services


def test_staff_recipients_by_subscription():
    NotificationRecipient.objects.create(email="owner@example.com")
    NotificationRecipient.objects.create(email="manager@example.com", preorders=False)
    NotificationRecipient.objects.create(email="old@example.com", is_active=False)

    assert sorted(services.staff_recipients(StaffEvent.ORDER)) == [
        "manager@example.com",
        "owner@example.com",
    ]
    assert services.staff_recipients(StaffEvent.PREORDER) == ["owner@example.com"]
    assert str(NotificationRecipient(email="a@example.com", name="Олена")) == (
        "Олена <a@example.com>"
    )


def test_customer_email_is_skipped_when_off_or_without_address():
    configure(customer_order=False)
    assert not services.notify_customer(
        CustomerEvent.ORDER, "t", "a@example.com", "uk", lambda: "s", {}
    )
    assert not services.notify_customer(CustomerEvent.STATUS, "t", "", "uk", lambda: "s", {})


def test_test_email_needs_a_mailbox():
    assert "логін і пароль" in services.send_test_email("a@example.com")


def test_test_email_is_sent_at_once(smtp):
    configure()
    assert services.send_test_email("admin@example.com") is None
    assert smtp.return_value.sendmail.call_args.args[1] == ["admin@example.com"]


def test_test_email_explains_the_error(smtp):
    configure()
    smtp.return_value.login.side_effect = smtplib.SMTPAuthenticationError(535, b"bad")
    assert "пароль застосунку" in services.send_test_email("admin@example.com")


def test_test_email_address(admin_user):
    assert services.admin_email(admin_user) == admin_user.email
    admin_user.email = ""
    assert services.admin_email(admin_user) == ""
    NotificationRecipient.objects.create(email="owner@example.com")
    assert services.admin_email(admin_user) == "owner@example.com"
