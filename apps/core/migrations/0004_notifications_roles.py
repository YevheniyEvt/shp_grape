"""
Permissions of the mail models for the owner role.

Only the owner sets up the mailbox and the recipients and sees failed emails; the manager gets
none of these. The group already exists, so the permissions are added to it.
"""

from django.db import migrations

OWNER = "Власник"

OWNER_PERMISSIONS = {
    "mailsettings": ("view", "change"),
    "notificationrecipient": ("view", "add", "change", "delete"),
    "emailfailure": ("view", "delete"),
}


def add_permissions(apps, schema_editor):
    ContentType = apps.get_model("contenttypes", "ContentType")
    Permission = apps.get_model("auth", "Permission")
    Group = apps.get_model("auth", "Group")
    group, _ = Group.objects.get_or_create(name=OWNER)
    for model, actions in OWNER_PERMISSIONS.items():
        # Permissions are normally created after all migrations: create the missing ones now.
        content_type, _ = ContentType.objects.get_or_create(app_label="notifications", model=model)
        for action in actions:
            permission, _ = Permission.objects.get_or_create(
                content_type=content_type,
                codename=f"{action}_{model}",
                defaults={"name": f"Can {action} {model}"},
            )
            group.permissions.add(permission)


def remove_permissions(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    mail = Permission.objects.filter(content_type__app_label="notifications")
    for group in Group.objects.filter(name=OWNER):
        group.permissions.remove(*mail)


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0003_inventory_roles"),
        ("notifications", "0002_default_mail_settings"),
    ]

    operations = [migrations.RunPython(add_permissions, remove_permissions)]
