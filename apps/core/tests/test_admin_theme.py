"""The admin theme: every page opens, dragging order, change history, dashboard."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.admin.sites import site
from django.urls import reverse
from django.utils import timezone

from apps.catalog.models import Taste, Variety, VarietyPhoto
from apps.catalog.tests.factories import TasteFactory, VarietyFactory, VarietyPhotoFactory
from apps.content.models import Article
from apps.content.tests.factories import ArticleFactory, GalleryAlbumFactory, NewsFactory
from apps.core.admin import SortableInlineFormSet
from apps.orders import selectors
from apps.orders.models import Order
from apps.orders.tests.factories import (
    ContactMessageFactory,
    OrderFactory,
    OrderItemFactory,
    PreOrderFactory,
)

pytestmark = pytest.mark.django_db

MODELS = sorted(site._registry, key=lambda model: model._meta.label)


@pytest.mark.parametrize("model", MODELS, ids=lambda model: model._meta.label)
def test_every_changelist_and_add_form_opens(admin_client, rf, admin_user, model):
    opts = model._meta
    name = f"admin:{opts.app_label}_{opts.model_name}"
    # A singleton has no list: it redirects to or shows its only form.
    assert admin_client.get(reverse(f"{name}_changelist"), follow=True).status_code == 200
    request = rf.get("/")
    request.user = admin_user
    if site._registry[model].has_add_permission(request) and opts.model_name != "sitesettings":
        assert admin_client.get(reverse(f"{name}_add")).status_code == 200


def test_list_rows_can_be_reordered_and_saved(admin_client):
    Taste.objects.all().delete()
    first, second = TasteFactory(order=0), TasteFactory(order=1)
    url = reverse("admin:catalog_taste_changelist")
    assert 'data-ordering-field="order"' in admin_client.get(url).content.decode()

    response = admin_client.post(
        url,
        {
            "form-TOTAL_FORMS": "2",
            "form-INITIAL_FORMS": "2",
            "form-0-id": str(first.pk),
            "form-0-order": "1",
            "form-1-id": str(second.pk),
            "form-1-order": "0",
            "_save": "Save",
        },
    )

    assert response.status_code == 302
    assert list(Taste.objects.all()) == [second, first]


def test_new_dictionary_goes_last(admin_client):
    TasteFactory(order=70)
    admin_client.post(reverse("admin:catalog_taste_add"), {"name_uk": "Новий", "name_en": ""})
    assert Taste.objects.get(name_uk="Новий").order == 71


@pytest.mark.parametrize("commit", [True, False])
def test_new_inline_rows_go_after_existing_ones(commit):
    from django.forms import inlineformset_factory

    variety = VarietyFactory()
    VarietyPhotoFactory(variety=variety, order=4)
    from apps.catalog.models import VarietyVideo

    formset_class = inlineformset_factory(
        Variety,
        VarietyVideo,
        formset=SortableInlineFormSet,
        fields=["youtube_url", "order"],
        extra=0,
    )
    variety.videos.create(youtube_url="https://youtu.be/dQw4w9WgXcQ", order=4)
    existing = variety.videos.get()
    data = {
        "videos-TOTAL_FORMS": "4",
        "videos-INITIAL_FORMS": "1",
        "videos-0-id": str(existing.pk),
        "videos-0-youtube_url": existing.youtube_url,
        "videos-0-order": "4",
        "videos-1-youtube_url": "https://youtu.be/aaaaaaaaaaa",
        "videos-1-order": "0",
        "videos-2-youtube_url": "https://youtu.be/bbbbbbbbbbb",
        "videos-2-order": "0",
        # Dragged to its place: the browser sends the new position.
        "videos-3-youtube_url": "https://youtu.be/ccccccccccc",
        "videos-3-order": "2",
    }
    formset = formset_class(data=data, instance=variety)
    assert formset.is_valid(), formset.errors
    saved = formset.save(commit=commit)
    if not commit:
        for video in saved:
            video.save()
    assert list(variety.videos.order_by("pk").values_list("order", flat=True)) == [4, 5, 6, 2]


def test_menu_shows_badges_of_unprocessed_requests(admin_client):
    PreOrderFactory.create_batch(37)
    html = admin_client.get(reverse("admin:index")).content.decode()
    assert "Передзамовлення" in html
    assert "37" in html


def test_variety_history_shows_who_changed_what(admin_client, admin_user):
    variety = VarietyFactory(frost_resistance=-20)
    admin_client.force_login(admin_user)
    admin_client.post(
        reverse("admin:catalog_variety_changelist"),
        {
            "form-TOTAL_FORMS": "1",
            "form-INITIAL_FORMS": "1",
            "form-0-id": str(variety.pk),
            "form-0-is_featured": "on",
            "form-0-is_published": "on",
            "_save": "Save",
        },
    )

    record = variety.history.first()
    assert record.history_user == admin_user
    delta = record.diff_against(record.prev_record)
    assert "is_featured" in delta.changed_fields
    response = admin_client.get(reverse("admin:catalog_variety_history", args=[variety.pk]))
    assert response.status_code == 200


def test_history_covers_every_language_and_no_counters(language):
    variety = VarietyFactory(name_uk="Рубін", name_en="Ruby")
    record = variety.history.first()
    assert (record.name_uk, record.name_en) == ("Рубін", "Ruby")
    fields = {field.name for field in variety.history.model._meta.fields}
    assert not fields & {"name", "views_count", "first_letter_uk", "description"}


def test_order_history_has_no_personal_data():
    fields = {field.name for field in Order.history.model._meta.fields}
    assert "status" in fields
    assert not fields & {
        "full_name",
        "phone",
        "email",
        "city",
        "delivery_office",
        "comment",
        "admin_note",
    }


def test_old_version_can_be_viewed_but_not_restored(admin_client):
    variety = VarietyFactory()
    url = reverse(
        "admin:catalog_variety_simple_history", args=[variety.pk, variety.history.first().pk]
    )
    assert admin_client.get(url).status_code == 200
    assert admin_client.post(url, {"name_uk": "Інша"}).status_code == 403


@pytest.mark.parametrize(
    ("factory", "path"),
    [
        (VarietyFactory, "catalog"),
        (NewsFactory, "news"),
        (ArticleFactory, "articles"),
        (GalleryAlbumFactory, "gallery"),
    ],
)
def test_view_on_site_links_only_to_published_objects(admin_client, settings, factory, path):
    settings.FRONTEND_URL = "https://site.test"
    model_admin = site._registry[factory._meta.model]
    visible = factory(is_published=True)
    assert model_admin.view_on_site(visible) == f"https://site.test/{path}/{visible.slug}"
    assert model_admin.view_on_site(factory(is_published=False)) is None
    opts = visible._meta
    html = admin_client.get(
        reverse(f"admin:{opts.app_label}_{opts.model_name}_change", args=[visible.pk])
    ).content.decode()
    assert f"https://site.test/{path}/{visible.slug}" in html


def test_view_on_site_respects_the_publication_date():
    future = ArticleFactory(published_at=timezone.localdate() + timedelta(days=1))
    assert site._registry[Article].view_on_site(future) is None


def test_only_the_about_page_has_a_public_address(settings):
    from apps.content.models import Page

    model_admin = site._registry[Page]
    assert model_admin.view_on_site(Page(slug="about")).endswith("/about")
    assert model_admin.view_on_site(Page(slug="other")) is None


def test_dashboard_shows_new_orders_and_figures(admin_client):
    variety = VarietyFactory(name_uk="Рубін", views_count=12)
    order = OrderFactory(number="261201-1111", total=Decimal("1234.50"))
    OrderItemFactory(order=order, variety=variety, quantity=7)
    ContactMessageFactory()

    response = admin_client.get(reverse("admin:index"))

    html = response.content.decode()
    assert "261201-1111" in html
    assert "1 234,50 грн" in html
    values = {card.title: card.value for card in response.context["cards"]}
    assert values["Нові замовлення"] == "1"
    assert values["Нові передзамовлення"] == "0"
    assert values["Нові повідомлення"] == "1"
    assert response.context["top_ordered"]["rows"] == [["Рубін", 7]]
    assert "Рубін" in str(response.context["top_viewed"]["rows"])


def test_dashboard_card_links_open(admin_client):
    for card in admin_client.get(reverse("admin:index")).context["cards"]:
        if card.url:
            response = admin_client.get(card.url)
            assert response.status_code == 200


def test_dashboard_of_a_user_without_permissions_is_empty(client, django_user_model):
    OrderFactory(number="261201-2222")
    user = django_user_model.objects.create_user("staff", password="password", is_staff=True)
    client.force_login(user)
    response = client.get(reverse("admin:index"))
    assert response.status_code == 200
    assert response.context["cards"] == []
    assert "261201-2222" not in response.content.decode()


def _order_at(moment, **kwargs):
    order = OrderFactory(**kwargs)
    Order.objects.filter(pk=order.pk).update(created_at=moment)
    return order


def test_period_totals_follow_the_kyiv_midnight_and_skip_cancelled():
    start = selectors._period_start(7)
    _order_at(start, total=Decimal(100))
    _order_at(start - timedelta(seconds=1), total=Decimal(1000))
    OrderFactory(total=Decimal(50), status=Order.Status.DONE)
    OrderFactory(total=Decimal(500), status=Order.Status.CANCELLED)

    totals = selectors.period_totals(7)

    assert (totals.count, totals.total) == (2, Decimal(150))
    assert timezone.localtime(start).hour == 0
    assert timezone.localtime(start).date() == timezone.localdate() - timedelta(days=6)


def test_period_totals_without_orders():
    assert selectors.period_totals(7) == selectors.PeriodTotals(0, Decimal(0))


def test_top_varieties_sum_quantities_without_cancelled_and_deleted():
    first, second = VarietyFactory(name_uk="А"), VarietyFactory(name_uk="Б")
    order = OrderFactory()
    OrderItemFactory(order=order, variety=first, quantity=2)
    OrderItemFactory(order=order, variety=first, kind="sapling", quantity=2)
    OrderItemFactory(order=order, variety=second, quantity=3)
    OrderItemFactory(order=order, variety=None, kind="sapling", quantity=50)
    cancelled = OrderFactory(status=Order.Status.CANCELLED)
    OrderItemFactory(order=cancelled, variety=second, quantity=40)

    assert selectors.top_varieties() == [
        {"name": "А", "quantity": 4},
        {"name": "Б", "quantity": 3},
    ]


def test_photo_inline_keeps_main_photo_rule(admin_client):
    variety = VarietyFactory()
    photo = VarietyPhotoFactory(variety=variety, is_main=True)
    assert VarietyPhoto.objects.get(pk=photo.pk).is_main
    html = admin_client.get(reverse("admin:catalog_variety_change", args=[variety.pk])).content
    assert b"photos-0-order" in html


def test_admin_checks_do_not_query_the_database(django_assert_num_queries):
    """Checks run before `migrate` on an empty database: a query there breaks new installs."""
    with django_assert_num_queries(0):
        assert site.check(None) == []
