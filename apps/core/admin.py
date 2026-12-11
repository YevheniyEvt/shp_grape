"""Admin building blocks shared by all apps (django-unfold theme)."""

from typing import Any

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import GroupAdmin as BaseGroupAdmin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.db.models import Max, Model, QuerySet
from django.http import HttpRequest, HttpResponse
from django.utils.html import format_html
from modeltranslation.admin import TabbedTranslationAdmin, TranslationTabularInline
from simple_history.admin import SimpleHistoryAdmin
from solo.admin import SingletonModelAdmin
from unfold.admin import ModelAdmin, TabularInline
from unfold.forms import AdminPasswordChangeForm, UserChangeForm, UserCreationForm

User = get_user_model()


def image_preview(url: str | None, size: int = 80) -> str:
    """A small preview of an image for lists and forms."""
    if not url:
        return "—"
    return format_html(
        '<img src="{}" alt="" style="max-width:{}px;max-height:{}px;border-radius:4px">',
        url,
        size,
        size,
    )


def _without(fields: Any, name: str) -> list:
    """Drop `name` from a fieldset's `fields`, including from grouped (tuple) rows."""
    result = []
    for field in fields:
        if isinstance(field, list | tuple):
            row = [item for item in field if item != name]
            if row:
                result.append(tuple(row))
        elif field != name:
            result.append(field)
    return result


def drop_field(fieldsets: Any, name: str) -> list:
    """Fieldsets without the field `name`; sections that become empty are dropped too."""
    result = []
    for title, options in fieldsets:
        fields = _without(options["fields"], name)
        if fields:
            result.append((title, {**options, "fields": fields}))
    return result


class BaseAdmin(ModelAdmin):
    """Base of every model admin: the unfold theme."""

    warn_unsaved_form = True
    list_fullwidth = True


class TranslatedAdmin(BaseAdmin, TabbedTranslationAdmin):
    """Admin of a translated model: a tab per language."""


class SingletonAdmin(SingletonModelAdmin):
    """
    django-solo admin with the unfold templates.

    solo's own templates replace the object tools with plain Django links, which overlap
    the unfold detail actions; the singleton breadcrumbs are not needed in unfold.
    """

    change_form_template = "admin/change_form.html"
    object_history_template = "admin/object_history.html"


class AutoSlugAdminMixin:
    """
    Admin for `AutoSlugMixin` models: the slug is generated, never typed in.

    The add form has no slug field; the change form shows it read-only.
    """

    def get_readonly_fields(self, request: HttpRequest, obj: Any = None) -> list[str]:
        readonly = list(super().get_readonly_fields(request, obj))  # type: ignore[misc]
        return readonly if "slug" in readonly else [*readonly, "slug"]

    def get_fieldsets(self, request: HttpRequest, obj: Any = None) -> list:
        fieldsets = super().get_fieldsets(request, obj)  # type: ignore[misc]
        return fieldsets if obj is not None else drop_field(fieldsets, "slug")


def next_order(queryset: QuerySet) -> int:
    last = queryset.aggregate(last=Max("order"))["last"]
    return 0 if last is None else last + 1


class SortableAdminMixin:
    """Rows of the list are dragged to change the `order` field; new objects go last."""

    ordering_field = "order"
    hide_ordering_field = True

    def get_exclude(self, request: HttpRequest, obj: Any = None) -> list[str]:
        return [*(super().get_exclude(request, obj) or []), "order"]  # type: ignore[misc]

    def save_model(self, request: HttpRequest, obj: Any, form: Any, change: bool) -> None:
        if not change:
            obj.order = next_order(type(obj)._default_manager.all())
        super().save_model(request, obj, form, change)  # type: ignore[misc]


class SortableInlineFormSet(TabularInline.formset):
    """New rows go after the existing ones unless they were dragged to another place."""

    def save_new(self, form: Any, commit: bool = True) -> Model:
        if "order" not in form.changed_data:
            siblings = self.model._default_manager.filter(**{self.fk.name: self.instance})
            # Rows of one request may be saved only after all of them are built.
            offset = len(self.new_objects) if hasattr(self, "new_objects") else 0
            form.instance.order = next_order(siblings) + (0 if commit else offset)
        return super().save_new(form, commit)


class SortableTranslatedInline(TabularInline, TranslationTabularInline):
    """Photos, videos: translated rows sorted by dragging. List `order` in `fields`."""

    formset = SortableInlineFormSet
    ordering_field = "order"
    hide_ordering_field = True
    extra = 0


class LimitedFieldsMixin:
    """
    Fine-grained editing: without `details_permission` only `basic_fields` can be changed.

    The limit applies to the form (other fields are read-only), to the editable columns of the
    list and to adding; inlines follow their own model permissions.
    """

    # Codename of the permission that allows editing every field.
    details_permission: str = ""
    basic_fields: tuple[str, ...] = ()

    def can_edit_details(self, request: HttpRequest) -> bool:
        return request.user.has_perm(f"{self.opts.app_label}.{self.details_permission}")

    def get_readonly_fields(self, request: HttpRequest, obj: Any = None) -> list[str]:
        readonly = list(super().get_readonly_fields(request, obj))
        if self.can_edit_details(request):
            return readonly
        others = [
            field.name
            for field in self.opts.concrete_fields
            if field.editable and not field.primary_key and field.name not in self.basic_fields
        ]
        return list(dict.fromkeys([*readonly, *others]))

    def has_add_permission(self, request: HttpRequest) -> bool:
        return super().has_add_permission(request) and self.can_edit_details(request)

    def _allowed_list_editable(self, request: HttpRequest) -> list[str]:
        editable = list(self.list_editable)
        if self.can_edit_details(request):
            return editable
        return [name for name in editable if name in self.basic_fields]

    def get_changelist_instance(self, request: HttpRequest) -> Any:
        changelist = super().get_changelist_instance(request)
        changelist.list_editable = self._allowed_list_editable(request)
        return changelist

    def get_changelist_formset(self, request: HttpRequest, **kwargs: Any) -> Any:
        # Django takes the columns from `list_editable`, whoever the user is.
        formset = super().get_changelist_formset(request, **kwargs)
        allowed = self._allowed_list_editable(request)
        for name in list(formset.form.base_fields):
            if name not in allowed:
                del formset.form.base_fields[name]
        return formset


class HistoryAdmin(SimpleHistoryAdmin):
    """
    Who changed what and when, read-only.

    Reverting is off: excluded fields (personal data, counters) are not in the history, so an
    old version can be viewed but not restored.
    """

    def history_form_view(
        self, request: HttpRequest, object_id: str, version_id: str, extra_context: Any = None
    ) -> HttpResponse:
        if request.method not in ("GET", "HEAD"):
            raise PermissionDenied
        return super().history_form_view(request, object_id, version_id, extra_context)


admin.site.unregister(User)
admin.site.unregister(Group)


@admin.register(User)
class UserAdmin(BaseUserAdmin, ModelAdmin):
    form = UserChangeForm
    add_form = UserCreationForm
    change_password_form = AdminPasswordChangeForm


@admin.register(Group)
class GroupAdmin(BaseGroupAdmin, ModelAdmin):
    pass
