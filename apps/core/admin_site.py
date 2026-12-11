"""Configuration callbacks of the admin theme (django-unfold): menu and version."""

from collections.abc import Callable
from typing import Any

from django.http import HttpRequest
from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _

from apps.core.version import get_project_version


def site_version(request: HttpRequest) -> str:
    return str(_("Version %(version)s") % {"version": get_project_version()})


def can_view(request: HttpRequest, label: str) -> bool:
    """Whether the user may open the list of `app.model`."""
    app_label, model = label.split(".")
    return request.user.has_perm(f"{app_label}.view_{model}") or request.user.has_perm(
        f"{app_label}.change_{model}"
    )


def _permission(label: str) -> Callable[[HttpRequest], bool]:
    return lambda request: can_view(request, label)


def _item(title: Any, icon: str, label: str, badge: str = "", view: str = "changelist") -> dict:
    item = {
        "title": title,
        "icon": icon,
        "link": reverse_lazy(f"admin:{label.replace('.', '_')}_{view}"),
        "permission": _permission(label),
    }
    return {**item, "badge": f"apps.core.dashboard.{badge}"} if badge else item


def navigation(request: HttpRequest) -> list[dict[str, Any]]:
    """The side menu; items the user may not see are hidden by the theme."""
    return [
        {
            "items": [
                {"title": _("Dashboard"), "icon": "dashboard", "link": reverse_lazy("admin:index")}
            ],
        },
        {
            "title": _("Orders and requests"),
            "items": [
                _item(_("Orders"), "shopping_cart", "orders.order", "new_orders"),
                _item(_("Pre-orders"), "event_upcoming", "orders.preorder", "new_preorders"),
                _item(_("Messages"), "mail", "orders.contactmessage", "new_messages"),
            ],
        },
        {
            "title": _("Catalog"),
            "items": [
                _item(_("Varieties"), "nutrition", "catalog.variety"),
                _item(_("Ripening periods"), "schedule", "catalog.ripeningperiod"),
                _item(_("Berry colours"), "palette", "catalog.berrycolor"),
                _item(_("Pulp consistencies"), "bubble_chart", "catalog.pulpconsistency"),
                _item(_("Tastes"), "restaurant", "catalog.taste"),
                _item(_("Growth vigour"), "potted_plant", "catalog.growthvigor"),
            ],
        },
        {
            "title": _("Inventory"),
            "items": [
                _item(_("Products and stock"), "inventory_2", "inventory.product", "low_stock"),
                _item(_("Stock journal"), "receipt_long", "inventory.stockmovement"),
                _item(_("Sales windows"), "date_range", "inventory.saleswindow"),
                _item(
                    _("Back-in-stock requests"),
                    "notifications",
                    "inventory.stocknotification",
                    "waiting_notifications",
                ),
            ],
        },
        {
            "title": _("Content"),
            "items": [
                _item(_("News"), "newspaper", "content.news"),
                _item(_("Articles"), "article", "content.article"),
                _item(_("Albums"), "photo_library", "content.galleryalbum"),
                _item(_("Pages"), "description", "content.page"),
                _item(_("Useful links"), "link", "content.usefullink"),
                _item(_("Site settings"), "settings", "content.sitesettings", view="changelist"),
            ],
        },
        {
            "title": _("Mail"),
            "items": [
                _item(_("Mail settings"), "mail", "notifications.mailsettings"),
                _item(_("Recipients"), "group", "notifications.notificationrecipient"),
                _item(_("Failed emails"), "error", "notifications.emailfailure"),
            ],
        },
        {
            "title": _("Access"),
            "items": [
                _item(_("Users"), "person", "auth.user"),
                _item(_("Groups"), "group", "auth.group"),
            ],
        },
    ]
