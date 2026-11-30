import json
import logging
import sys
from collections.abc import Iterator
from unittest import mock

import httpx
import pytest
import respx
from django.core.cache import cache
from django.test import RequestFactory
from django.urls import reverse

from apps.core import monitoring

TOKEN = "123:secret-token"
SEND_URL = f"{monitoring.TELEGRAM_API}/bot{TOKEN}/sendMessage"


@pytest.fixture(autouse=True)
def _clean_cache() -> Iterator[None]:
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def telegram(settings) -> Iterator[respx.Route]:
    settings.OPS_TELEGRAM_BOT_TOKEN = TOKEN
    settings.OPS_TELEGRAM_CHAT_ID = "-100"
    settings.SENTRY_ENVIRONMENT = "demo"
    with respx.mock(assert_all_called=False) as router:
        yield router.post(SEND_URL).mock(return_value=httpx.Response(200, json={"ok": True}))


def sent_texts(route: respx.Route) -> list[str]:
    return [json.loads(call.request.content)["text"] for call in route.calls]


def make_record(message="Boom", name="apps.orders.services", exc=None, request=None):
    exc_info = None
    if exc is not None:
        try:
            raise exc
        except type(exc):
            exc_info = sys.exc_info()
    record = logging.LogRecord(name, logging.ERROR, __file__, 10, message, (), exc_info)
    if request is not None:
        record.request = request
    return record


# --- Sentry ----------------------------------------------------------------------------------


def test_sentry_is_off_without_dsn():
    with mock.patch("sentry_sdk.init") as init:
        assert monitoring.init_sentry("", "demo", 0.1) is False
    init.assert_not_called()


def test_sentry_collects_no_personal_data():
    with mock.patch("sentry_sdk.init") as init:
        assert monitoring.init_sentry("https://key@sentry.example/1", "demo", 0.2) is True
    options = init.call_args.kwargs
    assert options["environment"] == "demo"
    assert options["traces_sample_rate"] == 0.2
    assert options["release"].startswith("shp-grape@")
    assert options["data_collection"] == {
        "user_info": False,
        "cookies": {"mode": "off"},
        "http_bodies": [],
        "url_query_params": {"mode": "off"},
        "stack_frame_variables": False,
    }


# --- send_ops_alert --------------------------------------------------------------------------


def test_silent_without_token(settings):
    settings.OPS_TELEGRAM_BOT_TOKEN = ""
    with respx.mock() as router:
        assert monitoring.send_ops_alert("text") is False
    assert not router.calls


def test_sends_html_message(telegram):
    assert monitoring.send_ops_alert("<b>Down</b>", "critical") is True
    payload = json.loads(telegram.calls.last.request.content)
    assert payload == {
        "chat_id": "-100",
        "text": "🔥 <b>Down</b>",
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }


def test_long_messages_are_cut(telegram):
    monitoring.send_ops_alert("x" * 5000)
    assert len(sent_texts(telegram)[0]) == monitoring.MAX_MESSAGE


def test_deduplicates_the_same_problem(telegram):
    assert monitoring.send_ops_alert("a", dedup_key="same") is True
    assert monitoring.send_ops_alert("b", dedup_key="same") is False
    assert monitoring.send_ops_alert("c", dedup_key="other") is True
    assert sent_texts(telegram) == ["🔴 a", "🔴 c"]


def test_hourly_limit(telegram):
    results = [monitoring.send_ops_alert(f"{n}") for n in range(monitoring.HOURLY_LIMIT + 3)]
    assert results.count(True) == monitoring.HOURLY_LIMIT
    assert results[-1] is False


def test_hourly_limit_survives_an_expired_counter(telegram):
    with mock.patch.object(cache, "incr", side_effect=ValueError):
        assert monitoring.send_ops_alert("a") is True


@pytest.mark.parametrize(
    "response",
    [httpx.Response(400, json={"ok": False}), httpx.ConnectTimeout("timeout")],
)
def test_telegram_failure_does_not_raise(settings, caplog, response):
    settings.OPS_TELEGRAM_BOT_TOKEN = TOKEN
    settings.OPS_TELEGRAM_CHAT_ID = "-100"
    with respx.mock() as router:
        route = router.post(SEND_URL)
        if isinstance(response, Exception):
            route.mock(side_effect=response)
        else:
            route.mock(return_value=response)
        assert monitoring.send_ops_alert("a") is False
    assert "Telegram alert failed" in caplog.text
    # The bot token is never written to the log.
    assert TOKEN not in caplog.text


# --- log records -----------------------------------------------------------------------------


def test_format_alert_with_exception_and_request(settings):
    settings.SENTRY_ENVIRONMENT = "demo"
    request = RequestFactory().post("/api/orders/?phone=0501234567", {"phone": "0501234567"})
    record = make_record("Internal Server Error: /api/orders/", exc=KeyError("k"), request=request)
    record.sentry_event_id = "abc123"

    text = monitoring.format_alert(record)

    assert text.startswith("<b>demo</b> · v")
    assert "<code>apps.orders.services</code>" in text
    assert "<code>POST /api/orders/</code>" in text
    assert "KeyError" in text
    assert "Sentry: <code>abc123</code>" in text
    # Neither the query string nor the body (customer data) is included.
    assert "0501234567" not in text


def test_format_alert_escapes_html():
    text = monitoring.format_alert(make_record("<script>"))
    assert "&lt;script&gt;" in text
    assert "<pre>" not in text


def test_dedup_key_groups_the_same_exception():
    first = make_record(exc=ValueError("one"))
    second = make_record(exc=ValueError("two"))
    other = make_record(exc=KeyError("one"))
    assert monitoring.alert_dedup_key(first) == monitoring.alert_dedup_key(second)
    assert monitoring.alert_dedup_key(first) != monitoring.alert_dedup_key(other)
    assert monitoring.alert_dedup_key(make_record("Failed %s")).endswith(f"{__file__}:10")


def test_handler_sends_errors(telegram):
    handler = monitoring.TelegramAlertHandler()
    handler.handle(make_record("Order failed", exc=RuntimeError("x")))
    handler.handle(make_record("Order failed", exc=RuntimeError("x")))  # duplicate
    assert len(telegram.calls) == 1
    assert "Order failed" in sent_texts(telegram)[0]


def test_handler_is_silent_without_token_and_for_its_own_logger(settings, telegram):
    handler = monitoring.TelegramAlertHandler()
    handler.handle(make_record(name="apps.core.monitoring"))
    settings.OPS_TELEGRAM_BOT_TOKEN = ""
    handler.handle(make_record())
    assert not telegram.calls


def test_handler_reports_its_own_failures():
    handler = monitoring.TelegramAlertHandler()
    with (
        mock.patch.object(monitoring, "telegram_enabled", return_value=True),
        mock.patch.object(monitoring, "format_alert", side_effect=RuntimeError),
        mock.patch.object(handler, "handleError") as handle_error,
    ):
        handler.handle(make_record())
    handle_error.assert_called_once()


def test_logging_config_routes_errors_to_telegram(telegram):
    logging.getLogger("apps.catalog.services").error("Broken: %s", "photo")
    logging.getLogger("apps.catalog.services").warning("Just a warning")
    assert len(telegram.calls) == 1
    assert "Broken: photo" in sent_texts(telegram)[0]


# --- Sentry webhook relay --------------------------------------------------------------------

WEBHOOK = reverse("core:sentry-webhook")


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (
            {
                "action": "created",
                "data": {
                    "issue": {
                        "title": "TypeError: x is undefined",
                        "web_url": "https://sentry.example/issues/1/",
                        "level": "error",
                        "project": {"slug": "frontend"},
                    }
                },
            },
            ("Sentry · frontend · created", "TypeError: x is undefined", "issues/1/", "error"),
        ),
        (
            {
                "action": "triggered",
                "data": {
                    "event": {
                        "title": "ChunkLoadError",
                        "web_url": "https://sentry.example/events/2/",
                        "environment": "demo",
                        "project": "frontend",
                        "level": "warning",
                    }
                },
            },
            ("Sentry · frontend · demo · triggered", "ChunkLoadError", "events/2/", "warning"),
        ),
        (
            {"project_name": "backend", "message": "<b>Boom</b>", "url": "https://s.example/3/"},
            ("Sentry · backend", "&lt;b&gt;Boom&lt;/b&gt;", "s.example/3/", "error"),
        ),
    ],
)
def test_sentry_webhook_alert_shapes(payload, expected):
    text, level, key = monitoring.sentry_webhook_alert(payload)
    header, title, url, expected_level = expected
    assert text.startswith(f"<b>{header}</b>\n{title}")
    assert url in text
    assert level == expected_level
    assert key.startswith("sentry|")


def test_sentry_webhook_alert_ignores_unknown_payloads():
    assert monitoring.sentry_webhook_alert({"action": "resolved", "data": {}}) is None


def test_webhook_is_off_without_secret(api_client):
    assert api_client.post(WEBHOOK, {}, format="json").status_code == 404


def test_webhook_checks_the_secret(api_client, settings, telegram):
    settings.SENTRY_WEBHOOK_SECRET = "s3cret"
    payload = {"data": {"issue": {"title": "Error in checkout", "web_url": "https://s/1"}}}

    denied = api_client.post(WEBHOOK, payload, format="json", HTTP_X_WEBHOOK_SECRET="wrong")
    accepted = api_client.post(WEBHOOK, payload, format="json", HTTP_X_WEBHOOK_SECRET="s3cret")
    ignored = api_client.post(WEBHOOK, [1, 2], format="json", HTTP_X_WEBHOOK_SECRET="s3cret")

    assert denied.status_code == 403
    assert accepted.status_code == 204
    assert ignored.status_code == 204
    assert len(telegram.calls) == 1
    assert "Error in checkout" in sent_texts(telegram)[0]
