"""
Permissions of the inventory models for the default roles.

The owner manages everything. The manager changes prices and records receipts, write-offs and
stocktaking, sees the sales windows and the back-in-stock requests. The groups already exist,
so the permissions are added to them; other permissions of the groups are left as they are.
"""

from django.db import migrations

OWNER = "Власник"
MANAGER = "Менеджер"

OWNER_PERMISSIONS = {
    "product": ("view", "add", "change", "delete"),
    "stockmovement": ("view", "add"),
    "saleswindow": ("view", "add", "change", "delete"),
    "stocknotification": ("view", "delete"),
}
MANAGER_PERMISSIONS = {
    "product": ("view", "change"),
    "stockmovement": ("view", "add"),
    "saleswindow": ("view",),
    "stocknotification": ("view",),
}


def _permissions(apps, wanted: dict[str, tuple[str, ...]]) -> list:
    ContentType = apps.get_model("contenttypes", "ContentType")
    Permission = apps.get_model("auth", "Permission")
    result = []
    for model, actions in wanted.items():
        # Permissions are normally created after all migrations: create the missing ones now.
        content_type, _ = ContentType.objects.get_or_create(app_label="inventory", model=model)
        for action in actions:
            permission, _ = Permission.objects.get_or_create(
                content_type=content_type,
                codename=f"{action}_{model}",
                defaults={"name": f"Can {action} {model}"},
            )
            result.append(permission)
    return result


def add_permissions(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    for name, wanted in ((OWNER, OWNER_PERMISSIONS), (MANAGER, MANAGER_PERMISSIONS)):
        group, _ = Group.objects.get_or_create(name=name)
        group.permissions.add(*_permissions(apps, wanted))


def remove_permissions(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    inventory = Permission.objects.filter(content_type__app_label="inventory")
    for group in Group.objects.filter(name__in=[OWNER, MANAGER]):
        group.permissions.remove(*inventory)


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0002_default_roles"),
        ("inventory", "0002_products_from_variety_prices"),
    ]

    operations = [migrations.RunPython(add_permissions, remove_permissions)]
