"""
Default mail settings (Gmail) and the first recipient.

The settings row gets the Gmail server and the site name as the sender name; the login and the
app password are filled in the admin. The address from the site settings, which got the owner's
notifications before, becomes the first recipient, unless it is a placeholder in a reserved
test domain (demo data), which receives no mail. Existing rows are left untouched.
"""

from django.db import migrations

SINGLETON_ID = 1

# Reserved for documentation and tests (RFC 2606, RFC 6761): mail there always bounces.
TEST_DOMAINS = ("example.com", "example.org", "example.net")
TEST_TLDS = (".test", ".example", ".invalid", ".localhost")


def is_deliverable(email):
    domain = email.rpartition("@")[2].lower()
    return domain not in TEST_DOMAINS and not domain.endswith(TEST_TLDS)


def create_defaults(apps, schema_editor):
    MailSettings = apps.get_model("notifications", "MailSettings")
    NotificationRecipient = apps.get_model("notifications", "NotificationRecipient")
    SiteSettings = apps.get_model("content", "SiteSettings")
    site = SiteSettings.objects.filter(pk=SINGLETON_ID).first()
    MailSettings.objects.get_or_create(
        pk=SINGLETON_ID,
        defaults={
            "host": "smtp.gmail.com",
            "port": 587,
            "security": "tls",
            "from_name": site.site_name if site else "",
        },
    )
    if site and site.email and is_deliverable(site.email):
        NotificationRecipient.objects.get_or_create(email=site.email)


def delete_defaults(apps, schema_editor):
    MailSettings = apps.get_model("notifications", "MailSettings")
    # Only a mailbox that was never set up: a saved login stays.
    MailSettings.objects.filter(pk=SINGLETON_ID, username="").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("notifications", "0001_initial"),
        ("content", "0004_default_content"),
    ]

    operations = [migrations.RunPython(create_defaults, delete_defaults)]
