"""The roles: the owner manages everything, the manager changes only what is allowed."""

import importlib

import pytest
from django.apps import apps
from django.contrib.admin.sites import site
from django.contrib.auth.models import Group, Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.catalog.models import Variety
from apps.catalog.tests.factories import TasteFactory, VarietyFactory, VarietyPhotoFactory
from apps.catalog.tests.test_admin import form_data, make_image
from apps.content.models import News, SiteSettings
from apps.content.tests.factories import NewsFactory
from apps.inventory.tests.factories import add_product
from apps.orders.models import ContactMessage, Order, PreOrder
from apps.orders.tests.factories import (
    ContactMessageFactory,
    OrderFactory,
    OrderItemFactory,
    PreOrderFactory,
)

pytestmark = pytest.mark.django_db

roles = importlib.import_module("apps.core.migrations.0002_default_roles")
inventory_roles = importlib.import_module("apps.core.migrations.0003_inventory_roles")
mail_roles = importlib.import_module("apps.core.migrations.0004_notifications_roles")


@pytest.fixture(autouse=True)
def _groups():
    # Transactional tests of other modules may have flushed the rows of the migration.
    roles.create_roles(apps, None)
    inventory_roles.add_permissions(apps, None)
    mail_roles.add_permissions(apps, None)


def login(client, django_user_model, group: str):
    user = django_user_model.objects.create_user("staff", password="password", is_staff=True)
    user.groups.add(Group.objects.get(name=group))
    client.force_login(user)
    return client


@pytest.fixture
def manager(client, django_user_model):
    return login(client, django_user_model, roles.MANAGER)


@pytest.fixture
def owner(client, django_user_model):
    return login(client, django_user_model, roles.OWNER)


def url(model, action, *args):
    return reverse(f"admin:{model}_{action}", args=args)


def test_roles_migration_is_repeatable_and_keeps_edited_groups():
    group = Group.objects.get(name=roles.MANAGER)
    group.permissions.clear()
    roles.create_roles(apps, None)
    assert Group.objects.filter(name=roles.MANAGER).count() == 1
    assert not group.permissions.exists()


def test_roles_use_existing_permissions_only():
    for group in Group.objects.all():
        for permission in group.permissions.select_related("content_type"):
            model = permission.content_type.model_class()
            assert model is not None, permission
            codenames = {
                f"{action}_{model._meta.model_name}"
                for action in ("view", "add", "change", "delete")
            } | {codename for codename, _name in model._meta.permissions}
            assert permission.codename in codenames


def test_reverse_migration_keeps_groups_in_use(django_user_model):
    user = django_user_model.objects.create_user("m")
    user.groups.add(Group.objects.get(name=roles.MANAGER))
    roles.remove_unused_roles(apps, None)
    assert list(Group.objects.values_list("name", flat=True)) == [roles.MANAGER]


# The manager


def test_manager_has_no_delete_or_add_permissions():
    codenames = Group.objects.get(name=roles.MANAGER).permissions.values_list("codename", flat=True)
    others = [name for name in codenames if not name.startswith(("view_", "change_"))]
    # Recording a receipt or a write-off adds a journal row.
    assert others == ["add_stockmovement"]


@pytest.mark.parametrize("action", ["add", "delete"])
@pytest.mark.parametrize("model", ["catalog_variety", "orders_order", "orders_preorder"])
def test_manager_cannot_add_or_delete(manager, model, action):
    factories = {
        "catalog_variety": VarietyFactory,
        "orders_order": OrderFactory,
        "orders_preorder": PreOrderFactory,
    }
    args = [factories[model]().pk] if action == "delete" else []
    assert manager.post(url(model, action, *args), {"post": "yes"}).status_code == 403


def test_manager_changes_only_prices_in_the_variety_form(manager):
    variety = VarietyFactory(name_uk="Рубін", is_published=True)
    product = add_product(variety, "cutting", 1, stock=4)
    VarietyPhotoFactory(variety=variety)
    address = url("catalog_variety", "change", variety.pk)
    page = manager.get(address)
    html = page.content.decode()
    assert page.status_code == 200
    assert 'name="products-0-price"' in html
    # The stock is changed only through movements.
    assert 'name="products-0-on_hand"' not in html
    for name in ("name_uk", "name_en", "ripening", "description_uk", "is_published"):
        assert f'name="{name}"' not in html
    assert "upload_photos" not in html

    data = form_data(manager, address) | {
        "products-0-price": "45",
        "name_uk": "Зламано",
        "description_uk": "<p>Зламано</p>",
        "is_featured": "on",
        "slug": "hacked",
        "photos-TOTAL_FORMS": "1",
        "photos-INITIAL_FORMS": "0",
        "photos-0-image": make_image("x.jpg"),
        "photos-0-order": "0",
        "upload_photos": make_image("y.jpg"),
    }
    data.pop("is_published", None)
    assert manager.post(address, data).status_code == 302

    variety.refresh_from_db()
    product.refresh_from_db()
    assert (product.price, product.on_hand) == (45, 4)
    assert (variety.name_uk, variety.slug) == ("Рубін", "rubin")
    assert variety.is_published
    assert not variety.is_featured
    assert "Зламано" not in (variety.description_uk or "")
    assert variety.photos.count() == 1


def test_manager_changes_prices_in_the_product_list(manager):
    product = add_product(VarietyFactory(), "cutting", 1)
    address = url("inventory_product", "changelist")
    html = manager.get(address).content.decode()
    assert 'name="form-0-price"' in html

    response = manager.post(
        address,
        {
            "form-TOTAL_FORMS": "1",
            "form-INITIAL_FORMS": "1",
            "form-0-id": str(product.pk),
            "form-0-price": "45",
            "_save": "Save",
        },
    )

    assert response.status_code == 302
    product.refresh_from_db()
    assert product.price == 45
    assert not product.is_active


def test_manager_records_stock_but_cannot_delete_products(manager):
    product = add_product(VarietyFactory(), "cutting", 1)
    address = reverse("admin:inventory_product_change_stock", args=[product.pk])
    data = {"operation": "receipt", "quantity": "7", "comment": ""}
    assert manager.post(address, data).status_code == 302
    product.refresh_from_db()
    assert product.on_hand == 7
    assert manager.get(url("inventory_product", "delete", product.pk)).status_code == 403
    assert manager.get(url("inventory_stockmovement", "changelist")).status_code == 200
    assert manager.get(url("inventory_saleswindow", "add")).status_code == 403


def test_list_limits_do_not_leak_between_users(manager, admin_user):
    """The model admin is shared by all requests: a limit must not stick to it."""
    VarietyFactory()
    address = url("catalog_variety", "changelist")
    manager.get(address)
    manager.force_login(admin_user)
    assert 'name="form-0-is_published"' in manager.get(address).content.decode()


def test_manager_imports_stock_but_not_varieties(manager):
    variety = VarietyFactory(name_uk="Рубін")
    assert manager.get(url("catalog_variety", "import")).status_code == 403

    text = f"slug,kind,price,receive\n{variety.slug},cutting,45,3"
    table = SimpleUploadedFile("stock.csv", text.encode())
    address = reverse("admin:inventory_product_import_stock")
    response = manager.post(address, {"table": table})
    assert response.status_code == 200
    product = variety.products.get()
    assert (product.price, product.on_hand) == (45, 3)
    variety.refresh_from_db()
    assert variety.name_uk == "Рубін"


def test_manager_cannot_import_photos_or_publish_the_price_list(manager):
    assert manager.get(reverse("admin:catalog_variety_photos")).status_code == 403
    assert manager.get(reverse("admin:catalog_variety_import_photos")).status_code == 403
    publish = reverse("admin:catalog_variety_publish_price_list")
    assert manager.post(publish, {"_form_submitted": "on"}).status_code == 403
    assert not SiteSettings.get_solo().price_list
    html = manager.get(url("catalog_variety", "changelist")).content.decode()
    assert publish not in html


def test_manager_downloads_the_price_list(manager):
    assert manager.get(reverse("admin:catalog_variety_price_list_pdf")).status_code == 200
    assert manager.get(reverse("admin:catalog_variety_price_list_xlsx")).status_code == 200


def test_manager_changes_only_status_and_note_of_an_order(manager):
    order = OrderFactory(full_name="Іван", phone="+380501234567")
    item = OrderItemFactory(order=order, quantity=1)
    address = url("orders_order", "change", order.pk)
    data = form_data(manager, address) | {
        "status": Order.Status.CONFIRMED,
        "admin_note": "Подзвонити",
        "full_name": "Зламано",
        "phone": "+380000000000",
        "items-0-quantity": "50",
    }
    assert manager.post(address, data).status_code == 302
    order.refresh_from_db()
    item.refresh_from_db()
    assert (order.status, order.admin_note) == (Order.Status.CONFIRMED, "Подзвонити")
    assert (order.full_name, order.phone) == ("Іван", "+380501234567")
    assert item.quantity == 1


def test_manager_changes_only_status_and_note_of_a_preorder(manager):
    preorder = PreOrderFactory(full_name="Оля")
    address = url("orders_preorder", "change", preorder.pk)
    data = form_data(manager, address) | {"status": "done", "full_name": "Зламано"}
    assert manager.post(address, data).status_code == 302
    preorder.refresh_from_db()
    assert (preorder.status, preorder.full_name) == (PreOrder.Status.DONE, "Оля")


def test_manager_uses_bulk_status_actions_and_prints(manager):
    order = OrderFactory()
    address = url("orders_order", "changelist")
    manager.post(address, {"action": "mark_shipped", "_selected_action": [order.pk]})
    assert Order.objects.get().status == Order.Status.SHIPPED
    for action in ("print_invoices", "print_picking_list"):
        response = manager.post(address, {"action": action, "_selected_action": [order.pk]})
        assert response["Content-Type"] == "application/pdf"


def test_manager_cannot_delete_orders_with_the_bulk_action(manager):
    order = OrderFactory()
    data = {"action": "delete_selected", "_selected_action": [order.pk], "post": "yes"}
    manager.post(url("orders_order", "changelist"), data)
    assert Order.objects.filter(pk=order.pk).exists()


def test_manager_processes_messages(manager):
    message = ContactMessageFactory()
    data = {"action": "mark_processed", "_selected_action": [message.pk]}
    manager.post(url("orders_contactmessage", "changelist"), data)
    assert ContactMessage.objects.get().is_processed


@pytest.mark.parametrize(
    "model",
    [
        "content_news",
        "content_article",
        "content_page",
        "content_galleryalbum",
        "content_usefullink",
        "content_sitesettings",
        "auth_user",
        "auth_group",
        "notifications_mailsettings",
        "notifications_notificationrecipient",
        "notifications_emailfailure",
    ],
)
def test_manager_does_not_see_content_and_users(manager, model):
    assert manager.get(url(model, "changelist")).status_code == 403


@pytest.mark.parametrize("action", ["import", "export"])
def test_manager_cannot_import_or_export_content(manager, action):
    assert manager.get(url("content_news", action)).status_code == 403


def test_manager_cannot_reorder_reference_lists(manager):
    taste = TasteFactory(order=5)
    data = {
        "form-TOTAL_FORMS": "1",
        "form-INITIAL_FORMS": "1",
        "form-0-id": str(taste.pk),
        "form-0-order": "0",
        "_save": "Save",
    }
    manager.post(url("catalog_taste", "changelist"), data)
    taste.refresh_from_db()
    assert taste.order == 5


def test_manager_menu_has_only_allowed_sections(manager):
    html = manager.get(reverse("admin:index")).content.decode()
    assert url("orders_order", "changelist") in html
    assert url("content_news", "changelist") not in html
    assert url("auth_user", "changelist") not in html


def test_manager_cannot_restore_old_versions(manager):
    variety = VarietyFactory(name_uk="Рубін")
    record = variety.history.first()
    address = reverse("admin:catalog_variety_simple_history", args=[variety.pk, record.pk])
    assert manager.post(address, {"name_uk": "Зламано"}).status_code == 403


# A user who may only look


@pytest.fixture
def viewer(client, django_user_model):
    user = django_user_model.objects.create_user("viewer", password="password", is_staff=True)
    user.user_permissions.set(Permission.objects.filter(codename__startswith="view_"))
    client.force_login(user)
    return client


@pytest.mark.parametrize(
    ("factory", "model", "action"),
    [
        (OrderFactory, "orders_order", "mark_done"),
        (PreOrderFactory, "orders_preorder", "mark_done"),
        (ContactMessageFactory, "orders_contactmessage", "mark_processed"),
    ],
)
def test_viewer_cannot_run_actions(viewer, factory, model, action):
    obj = factory()
    before = type(obj).objects.values().get()
    data = {"action": action, "_selected_action": [obj.pk]}
    viewer.post(url(model, "changelist"), data)
    assert type(obj).objects.values().get() == before


def test_viewer_cannot_import(viewer):
    for model in ("catalog_variety", "content_news"):
        assert viewer.get(url(model, "import")).status_code == 403
        assert viewer.post(url(model, "process_import"), {}).status_code == 403


# The owner


def test_owner_manages_the_catalog_and_content(owner):
    for model in ("catalog_variety", "catalog_taste", "content_news", "content_article"):
        assert owner.get(url(model, "add")).status_code == 200
    html = owner.get(url("catalog_variety", "change", VarietyFactory().pk)).content.decode()
    assert 'name="name_uk"' in html
    assert "upload_photos" in html
    assert owner.get(url("content_sitesettings", "changelist"), follow=True).status_code == 200


def test_owner_imports_news(owner):
    news = NewsFactory(title_uk="Стара")
    rows = [
        "slug;title_uk;published_at;is_published",
        f"{news.slug};Нова;31.12.2025;ні",
        ";Друга;2026-01-02;",
    ]
    text = "\n".join(rows)
    file = SimpleUploadedFile("n.csv", text.encode())
    response = owner.post(
        url("content_news", "import"), {"resource": "0", "format": "1", "import_file": file}
    )
    owner.post(url("content_news", "process_import"), response.context["confirm_form"].initial)

    news.refresh_from_db()
    assert (news.title_uk, news.is_published) == ("Нова", False)
    assert news.published_at.isoformat() == "2025-12-31"
    assert News.objects.get(slug="druha").published_at.isoformat() == "2026-01-02"


def test_owner_sets_up_the_mail(owner):
    assert (
        owner.get(url("notifications_mailsettings", "changelist"), follow=True).status_code == 200
    )
    assert owner.get(url("notifications_notificationrecipient", "add")).status_code == 200
    assert owner.get(url("notifications_emailfailure", "changelist")).status_code == 200
    html = owner.get(reverse("admin:index")).content.decode()
    assert url("notifications_notificationrecipient", "changelist") in html


def test_mail_permissions_go_away_with_the_migration():
    mail_roles.remove_permissions(apps, None)
    owner = Group.objects.get(name=roles.OWNER)
    assert not owner.permissions.filter(content_type__app_label="notifications").exists()


def test_owner_does_not_manage_users(owner):
    assert owner.get(url("auth_user", "changelist")).status_code == 403


def test_owner_edits_every_order_field(owner):
    html = owner.get(url("orders_order", "change", OrderFactory().pk)).content.decode()
    assert 'name="full_name"' in html


def test_limited_admins_protect_existing_fields():
    """`basic_fields` and the permission must exist: a typo would open or close everything."""
    for model in (Variety, Order, PreOrder):
        model_admin = site._registry[model]
        names = {field.name for field in model._meta.fields}
        assert set(model_admin.basic_fields) <= names
        assert model_admin.details_permission in dict(model._meta.permissions)
