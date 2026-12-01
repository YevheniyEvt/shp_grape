"""Admin of the catalog: varieties, photos, videos, prices, import and reference lists."""

from typing import Any

from django import forms
from django.conf import settings
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.core.validators import FileExtensionValidator
from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import path, reverse
from django.utils.translation import gettext, ngettext
from django.utils.translation import gettext_lazy as _
from unfold.decorators import action
from unfold.widgets import UnfoldAdminFileFieldWidget, UnfoldBooleanWidget

from apps.catalog import photo_import, pricelist, services
from apps.catalog.models import Variety, VarietyPhoto, VarietyVideo
from apps.catalog.resources import PRICE_COLUMNS, PriceResource, VarietyResource, import_template
from apps.catalog.selectors import DICTIONARY_MODELS, card_photos_prefetch
from apps.core.admin import (
    AutoSlugAdminMixin,
    HistoryAdmin,
    LimitedFieldsMixin,
    SortableAdminMixin,
    SortableTranslatedInline,
    TranslatedAdmin,
    drop_field,
    image_preview,
)
from apps.core.imports import XLSX, TableImportMixin
from apps.core.responses import download


class DictionaryAdmin(AutoSlugAdminMixin, SortableAdminMixin, TranslatedAdmin):
    list_display = ["name", "slug", "variety_count"]
    search_fields = ["name_uk", "name_en", "slug"]

    @admin.display(description=_("varieties"))
    def variety_count(self, obj) -> int:
        return obj.varieties.count()


for model in DICTIONARY_MODELS.values():
    admin.site.register(model, DictionaryAdmin)


class MultipleFileInput(UnfoldAdminFileFieldWidget):
    allow_multiple_selected = True


class MultipleImageField(forms.ImageField):
    """Accepts several images at once and validates each of them."""

    def __init__(self, *args, **kwargs) -> None:
        kwargs.setdefault("widget", MultipleFileInput(attrs={"accept": "image/*"}))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        single_clean = super().clean
        if isinstance(data, list | tuple):
            return [single_clean(item, initial) for item in data]
        return [single_clean(data, initial)] if data else []


class VarietyAdminForm(forms.ModelForm):
    upload_photos = MultipleImageField(
        label=_("Add photos"),
        required=False,
        help_text=_("Select several files at once; they are added after the existing photos."),
    )

    class Meta:
        model = Variety
        exclude: list[str] = []


class PhotoArchiveForm(forms.Form):
    """Upload of a ZIP archive with photos."""

    archive = forms.FileField(
        label=_("ZIP archive"),
        widget=UnfoldAdminFileFieldWidget(attrs={"accept": ".zip"}),
        validators=[FileExtensionValidator(["zip"])],
        help_text=_("Files are named after the slug of the variety: rubin_1.jpg, rubin_2.jpg."),
    )
    check_only = forms.BooleanField(
        label=_("Only check the archive"),
        required=False,
        initial=True,
        widget=UnfoldBooleanWidget,
        help_text=_("Shows what would be added. Untick and choose the file again to add photos."),
    )


class VarietyPhotoInline(SortableTranslatedInline):
    model = VarietyPhoto
    fields = ["preview", "image", "alt", "is_main", "order"]
    readonly_fields = ["preview"]

    @admin.display(description=_("preview"))
    def preview(self, photo: VarietyPhoto) -> str:
        return image_preview(photo.thumb.url if photo.pk and photo.image else None)


class VarietyVideoInline(SortableTranslatedInline):
    model = VarietyVideo
    fields = ["youtube_url", "title", "order"]


@admin.register(Variety)
class VarietyAdmin(
    LimitedFieldsMixin, AutoSlugAdminMixin, TableImportMixin, HistoryAdmin, TranslatedAdmin
):
    form = VarietyAdminForm
    details_permission = "edit_variety_details"
    basic_fields = PRICE_COLUMNS
    resource_classes = [PriceResource, VarietyResource]

    actions_list = [
        {
            "title": _("Price list"),
            "icon": "request_quote",
            "items": ["price_list_pdf", "price_list_xlsx", "publish_price_list"],
        },
        {
            "title": _("Import tools"),
            "icon": "upload_file",
            "items": ["download_template", "import_photos"],
        },
    ]
    inlines = [VarietyPhotoInline, VarietyVideoInline]
    list_display = [
        "thumbnail",
        "name",
        "ripening",
        "cutting_price",
        "cutting_available",
        "sapling_price",
        "sapling_available",
        "is_featured",
        "is_published",
        "views_count",
    ]
    list_display_links = ["thumbnail", "name"]
    list_editable = [*PRICE_COLUMNS, "is_featured", "is_published"]
    list_filter = [
        "is_published",
        "is_featured",
        "cutting_available",
        "sapling_available",
        "ripening",
        "berry_color",
        "taste",
    ]
    list_select_related = ["ripening"]
    search_fields = ["name_uk", "name_en", "alt_names_uk", "alt_names_en", "slug"]
    readonly_fields = ["views_count", "created_at", "updated_at"]
    fieldsets = [
        (None, {"fields": ["name", "slug", "alt_names", "author", "is_published", "is_featured"]}),
        (
            _("Characteristics"),
            {
                "fields": [
                    "ripening",
                    "berry_color",
                    "pulp",
                    "taste",
                    "vigor",
                    ("bunch_weight_min", "bunch_weight_max"),
                    ("berry_weight_min", "berry_weight_max"),
                    ("berry_size_min", "berry_size_max"),
                    ("disease_susceptibility_min", "disease_susceptibility_max"),
                    "frost_resistance",
                ]
            },
        ),
        (
            _("Prices and availability"),
            {
                "fields": [
                    ("cutting_price", "cutting_available"),
                    ("sapling_price", "sapling_available"),
                ]
            },
        ),
        (_("Description"), {"fields": ["description"]}),
        (_("Photos"), {"fields": ["upload_photos"]}),
        (_("Statistics"), {"fields": ["views_count", "created_at", "updated_at"]}),
    ]

    def get_queryset(self, request: HttpRequest) -> QuerySet[Variety]:
        return super().get_queryset(request).prefetch_related(card_photos_prefetch())

    def get_fieldsets(self, request: HttpRequest, obj: Any = None) -> list:
        fieldsets = super().get_fieldsets(request, obj)
        if self.can_edit_details(request):
            return fieldsets
        return drop_field(fieldsets, "upload_photos")

    def get_urls(self) -> list:
        view = self.admin_site.admin_view(self.photos_view)
        return [path("photos-import/", view, name="catalog_variety_photos"), *super().get_urls()]

    def view_on_site(self, obj: Variety) -> str | None:
        return f"{settings.FRONTEND_URL}/catalog/{obj.slug}" if obj.is_published else None

    @admin.display(description=_("photo"))
    def thumbnail(self, variety: Variety) -> str:
        photos = getattr(variety, "card_photos", None) or []
        return image_preview(photos[0].thumb.url if photos else None, size=60)

    def save_related(self, request: HttpRequest, form, formsets, change) -> None:
        super().save_related(request, form, formsets, change)
        files = form.cleaned_data.get("upload_photos") or []
        if files and self.can_edit_details(request):
            services.add_photos(form.instance, files)

    @action(description=_("Download PDF"), permissions=["view"])
    def price_list_pdf(self, request: HttpRequest) -> HttpResponse:
        return download(pricelist.price_list_pdf(), "price-list.pdf", "application/pdf")

    @action(description=_("Download XLSX"), permissions=["view"])
    def price_list_xlsx(self, request: HttpRequest) -> HttpResponse:
        return download(pricelist.price_list_xlsx(), "price-list.xlsx", XLSX.CONTENT_TYPE)

    @action(
        description=_("Publish on the site"),
        permissions=["publish"],
        dialog={
            "title": _("Publish the price list"),
            "description": _("The price list visitors download is replaced with a new PDF."),
            "form_submit_text": _("Publish"),
        },
    )
    def publish_price_list(self, request: HttpRequest, form: Any) -> HttpResponse:
        # The content app depends on the catalog, so it is imported when needed.
        from apps.content.services import publish_price_list

        publish_price_list(pricelist.price_list_pdf())
        messages.success(request, gettext("The price list on the site is updated."))
        url = reverse("admin:catalog_variety_changelist")
        return HttpResponse(headers={"HX-Redirect": url})

    @action(description=_("Excel template"), permissions=["view"])
    def download_template(self, request: HttpRequest) -> HttpResponse:
        return download(import_template(), "varieties-template.xlsx", XLSX.CONTENT_TYPE)

    @action(description=_("Photos from a ZIP archive"), permissions=["details"])
    def import_photos(self, request: HttpRequest) -> HttpResponse:
        return self.photos_view(request)

    # A method, not "content.change_sitesettings": the theme checks such names in the database,
    # which breaks every command (even `migrate`) on an empty one.
    def has_publish_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return request.user.has_perm("content.change_sitesettings")

    def has_details_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return self.can_edit_details(request) and request.user.has_perm("catalog.add_varietyphoto")

    def photos_view(self, request: HttpRequest) -> HttpResponse:
        if not self.has_details_permission(request):
            raise PermissionDenied
        form = PhotoArchiveForm(request.POST or None, request.FILES or None)
        report = None
        if request.method == "POST" and form.is_valid():
            check_only = form.cleaned_data["check_only"]
            try:
                report = photo_import.import_photos(form.cleaned_data["archive"], check_only)
            except photo_import.ArchiveError as error:
                form.add_error("archive", str(error))
            else:
                self._report_photos(request, report, check_only)
        context = {
            **self.admin_site.each_context(request),
            "title": gettext("Photos from a ZIP archive"),
            "opts": self.opts,
            "form": form,
            "report": report,
        }
        return render(request, "admin/catalog/photo_import.html", context)

    @staticmethod
    def _report_photos(
        request: HttpRequest, report: photo_import.PhotoReport, check_only: bool
    ) -> None:
        count = len(report.added)
        if report.errors:
            messages.error(request, gettext("Nothing was added: fix the errors and try again."))
        elif check_only:
            text = ngettext("%d photo can be added.", "%d photos can be added.", count) % count
            messages.info(request, text)
        else:
            text = ngettext("%d photo added.", "%d photos added.", count) % count
            messages.success(request, text)
