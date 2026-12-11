"""Admin of the mail: the mailbox settings with a test email, the recipients, failed emails."""

from typing import Any

from django import forms
from django.contrib import admin, messages
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.urls import reverse
from django.utils.html import format_html
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _
from unfold.decorators import action
from unfold.widgets import UnfoldAdminPasswordWidget

from apps.core.admin import BaseAdmin, SingletonAdmin
from apps.notifications import services
from apps.notifications.models import EmailFailure, MailSettings, NotificationRecipient

APP_PASSWORDS_URL = "https://myaccount.google.com/apppasswords"
GMAIL_APP_PASSWORD_LENGTH = 16

# Failed emails are stored by template name: show what the email was.
EVENT_LABELS = {
    "orders/email/order_owner": _("New order (staff)"),
    "orders/email/order_customer": _("Order confirmation"),
    "orders/email/order_status": _("Order status change"),
    "orders/email/preorder_owner": _("New pre-order"),
    "orders/email/contact_owner": _("Contact form message"),
    "inventory/email/back_in_stock": _("Back in stock"),
}


class MailSettingsForm(forms.ModelForm):
    # The saved password is never shown; an empty field keeps it. Browsers take a login and
    # a password field for a sign-in form and fill in the admin's own password: forbid it.
    password = forms.CharField(
        label=_("password"),
        required=False,
        widget=UnfoldAdminPasswordWidget(
            render_value=False, attrs={"autocomplete": "new-password"}
        ),
        help_text=_("Leave empty to keep the saved password."),
    )

    class Meta:
        model = MailSettings
        exclude: list[str] = []

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs["autocomplete"] = "off"
        # A placeholder, not a value: it shows that a password is saved and is never sent.
        if self.instance.password:
            self.fields["password"].widget.attrs["placeholder"] = "•••••••• " + gettext("saved")
        else:
            self.fields["password"].widget.attrs["placeholder"] = gettext("not set")

    def clean_password(self) -> str | None:
        password = self.cleaned_data["password"].replace(" ", "")
        host = self.cleaned_data.get("host", "")
        if password and host.endswith("gmail.com") and len(password) != GMAIL_APP_PASSWORD_LENGTH:
            raise forms.ValidationError(
                _("A Gmail app password has 16 letters. Copy it from the Google page.")
            )
        return password or self.instance.password


def gmail_help() -> str:
    return format_html(
        "{}<ol style='list-style:decimal;margin:8px 0 0 20px'>"
        "<li>{}</li>"
        "<li>{} <a href='{}' target='_blank' rel='noopener' class='underline'>{}</a>.</li>"
        "<li>{}</li><li>{}</li></ol>",
        gettext("How to send from Gmail:"),
        gettext("Turn on 2-Step Verification in the Google account."),
        gettext("Create an app password on the page"),
        APP_PASSWORDS_URL,
        gettext("App passwords"),
        gettext("Enter the Gmail address as the login and the 16 letters as the password."),
        gettext("Save, then press «Send a test email»."),
    )


@admin.register(MailSettings)
class MailSettingsAdmin(BaseAdmin, SingletonAdmin):
    form = MailSettingsForm
    actions_detail = ["send_test_email"]

    def get_fieldsets(self, request: HttpRequest, obj: Any = None) -> list:
        return [
            (
                _("Mailbox"),
                {
                    "fields": [
                        ("host", "port", "security"),
                        "username",
                        "password",
                        ("from_name", "from_email"),
                    ],
                    "description": gmail_help(),
                },
            ),
            (
                _("Emails to customers"),
                {"fields": ["customer_order", "customer_status", "customer_back_in_stock"]},
            ),
        ]

    @action(description=_("Send a test email"), icon="send", permissions=["test_email"])
    def send_test_email(self, request: HttpRequest, object_id: int) -> HttpResponse:
        back = HttpResponseRedirect(reverse("admin:notifications_mailsettings_change"))
        to = services.admin_email(request.user)
        if not to:
            messages.error(request, gettext("Add an email to your user or a recipient first."))
            return back
        if error := services.send_test_email(to):
            messages.error(request, error)
        else:
            messages.success(
                request, gettext("The test email is sent to %(email)s.") % {"email": to}
            )
        return back

    def has_test_email_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return self.has_change_permission(request, obj)


@admin.register(NotificationRecipient)
class NotificationRecipientAdmin(BaseAdmin):
    list_display = ["email", "name", "is_active", "orders", "preorders", "messages"]
    list_editable = ["is_active", "orders", "preorders", "messages"]
    search_fields = ["email", "name"]
    fieldsets = [
        (None, {"fields": ["email", "name", "is_active"]}),
        (_("Notify about"), {"fields": ["orders", "preorders", "messages"]}),
    ]


@admin.register(EmailFailure)
class EmailFailureAdmin(BaseAdmin):
    """Emails that failed after all attempts; no addresses or texts are kept."""

    list_display = ["created_at", "event_label", "attempts", "error"]
    list_filter = ["event", "created_at"]
    date_hierarchy = "created_at"

    @admin.display(description=_("email"), ordering="event")
    def event_label(self, failure: EmailFailure) -> str:
        return str(EVENT_LABELS.get(failure.event, failure.event))

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False
