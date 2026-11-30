import warnings

import pytest
from django.contrib.admin import ActionLocation
from django.contrib.admin.sites import site
from django.test import RequestFactory

from apps.content.models import UsefulLink
from apps.content.tests.factories import UsefulLinkFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def request_(admin_user):
    request = RequestFactory().get("/")
    request.user = admin_user
    return request


def test_sortable_admin_uses_the_new_actions_signature(request_):
    model_admin = site._registry[UsefulLink]
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        change_list = model_admin._get_actions_with_action_location(request_)
        change_form = model_admin._get_actions_with_action_location(
            request_, action_location=ActionLocation.CHANGE_FORM
        )
    assert "delete_selected" in change_list
    assert "delete_selected" not in change_form


def test_move_to_page_actions_remain(request_):
    UsefulLinkFactory.create_batch(3)
    model_admin = site._registry[UsefulLink]
    # The changelist view sets `enable_sorting`; the page size forces several pages.
    model_admin.list_per_page, model_admin.enable_sorting = 1, True
    try:
        actions = model_admin.get_actions(request_)
    finally:
        del model_admin.list_per_page, model_admin.enable_sorting
    assert any(name.startswith("move_to_") for name in actions)
