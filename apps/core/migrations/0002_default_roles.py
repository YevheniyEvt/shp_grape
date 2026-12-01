"""Default roles: the owner manages everything, the manager processes orders and prices."""

from django.conf import settings
from django.db import migrations

OWNER = "Власник"
MANAGER = "Менеджер"

CATALOG = [
    "ripeningperiod",
    "berrycolor",
    "pulpconsistency",
    "taste",
    "growthvigor",
    "variety",
    "varietyphoto",
    "varietyvideo",
]
CONTENT = [
    "sitesettings",
    "news",
    "article",
    "articlephoto",
    "articlevideo",
    "usefullink",
    "page",
    "galleryalbum",
    "galleryphoto",
]
ORDERS = ["order", "orderitem", "preorder", "contactmessage"]

# (app, model) -> codenames; the names are only shown in the admin and are overwritten by Django.
CUSTOM = {
    ("catalog", "variety"): "edit_variety_details",
    ("orders", "order"): "edit_order_details",
    ("orders", "preorder"): "edit_preorder_details",
}

MANAGER_CHANGES = [
    ("catalog", "variety"),
    ("orders", "order"),
    ("orders", "preorder"),
    ("orders", "contactmessage"),
]


def create_roles(apps, schema_editor):
    ContentType = apps.get_model("contenttypes", "ContentType")
    Permission = apps.get_model("auth", "Permission")
    Group = apps.get_model("auth", "Group")

    def permission(app, model, codename):
        # Permissions are normally created after all migrations: create the missing ones now.
        content_type, _ = ContentType.objects.get_or_create(app_label=app, model=model)
        action = codename.split("_")[0]
        name = {
            "edit_variety_details": "Can edit every field of a variety",
            "edit_order_details": "Can edit every field of an order",
            "edit_preorder_details": "Can edit every field of a pre-order",
        }.get(codename, f"Can {action} {model}")
        return Permission.objects.get_or_create(
            content_type=content_type, codename=codename, defaults={"name": name}
        )[0]

    models = [
        (app, model)
        for app, names in (("catalog", CATALOG), ("content", CONTENT), ("orders", ORDERS))
        for model in names
    ]
    owner, created = Group.objects.get_or_create(name=OWNER)
    if created:
        owner.permissions.set(
            [
                permission(app, model, f"{action}_{model}")
                for app, model in models
                for action in ("view", "add", "change", "delete")
            ]
            + [permission(app, model, codename) for (app, model), codename in CUSTOM.items()]
        )
    manager, created = Group.objects.get_or_create(name=MANAGER)
    if created:
        manager.permissions.set(
            [
                permission(app, model, f"view_{model}")
                for app, model in models
                if app in ("catalog", "orders")
            ]
            + [permission(app, model, f"change_{model}") for app, model in MANAGER_CHANGES]
        )


def remove_unused_roles(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    Group.objects.filter(name__in=[OWNER, MANAGER], user__isnull=True).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0001_postgres_extensions"),
        ("catalog", "0004_variety_history"),
        ("content", "0004_default_content"),
        ("orders", "0002_order_history"),
        ("auth", "0012_alter_user_first_name_max_length"),
        ("contenttypes", "0002_remove_content_type_name"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [migrations.RunPython(create_roles, remove_unused_roles)]
