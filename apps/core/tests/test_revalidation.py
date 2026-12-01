"""On-demand revalidation of the frontend cache."""

import json

import httpx
import pytest
import respx
from django.db import transaction

from apps.catalog.tests.factories import TasteFactory, VarietyFactory
from apps.content.models import SiteSettings
from apps.content.tests.factories import NewsFactory
from apps.core import revalidation
from apps.orders.tests.factories import OrderFactory

pytestmark = pytest.mark.django_db

URL = "http://front.test/api/revalidate"


class FakeTimer:
    """Runs nothing by itself: the test calls `flush()`."""

    started = 0

    def __init__(self, delay, callback):
        self.callback = callback

    def start(self):
        FakeTimer.started += 1


@pytest.fixture(autouse=True)
def _enabled(settings, monkeypatch):
    settings.REVALIDATE_URL = URL
    settings.REVALIDATE_SECRET = "secret"
    monkeypatch.setattr(revalidation.threading, "Timer", FakeTimer)
    FakeTimer.started = 0
    revalidation._pending.clear()
    yield
    revalidation._pending.clear()


@pytest.fixture
def commit(django_capture_on_commit_callbacks):
    return lambda: django_capture_on_commit_callbacks(execute=True)


def test_many_saves_make_one_request(commit):
    with commit():
        VarietyFactory.create_batch(5)
        NewsFactory()
    assert FakeTimer.started == 1
    with respx.mock:
        route = respx.post(URL).mock(httpx.Response(200))
        revalidation.flush()
        revalidation.flush()
    assert route.call_count == 1
    request = route.calls[0].request
    assert json.loads(request.content) == {"tags": ["catalog", "content"]}
    assert request.headers["X-Revalidate-Secret"] == "secret"


@pytest.mark.parametrize(
    ("change", "tag"),
    [
        (lambda: TasteFactory(), "catalog"),
        (lambda: VarietyFactory().delete(), "catalog"),
        (lambda: NewsFactory(), "content"),
        (lambda: SiteSettings.get_solo().save(), "content"),
    ],
)
def test_changed_objects_mark_their_tag(commit, change, tag):
    with commit():
        change()
    assert tag in revalidation._pending


def test_orders_do_not_refresh_the_site(commit):
    with commit():
        OrderFactory()
    assert not revalidation._pending


def test_rolled_back_change_is_not_announced(commit):
    with commit(), transaction.atomic():
        NewsFactory()
        transaction.set_rollback(True)
    assert not revalidation._pending


@pytest.mark.parametrize("name", ["REVALIDATE_URL", "REVALIDATE_SECRET"])
def test_disabled_without_settings(settings, commit, name):
    setattr(settings, name, "")
    with commit():
        NewsFactory()
    assert not revalidation._pending


@pytest.mark.parametrize(
    "answer", [httpx.Response(403), httpx.ConnectError("down"), httpx.ReadTimeout("slow")]
)
def test_frontend_failure_is_only_logged(caplog, answer):
    with respx.mock:
        route = respx.post(URL)
        if isinstance(answer, httpx.Response):
            route.mock(answer)
        else:
            route.mock(side_effect=answer)
        assert revalidation.send(["catalog"]) is False
    assert "revalidation failed" in caplog.text
    assert "secret" not in caplog.text
    assert all(record.levelname == "WARNING" for record in caplog.records if "apps" in record.name)
