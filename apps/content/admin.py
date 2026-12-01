"""Admin of the content app."""

from django import forms
from django.conf import settings
from django.contrib import admin
from django.http import HttpRequest
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from solo.admin import SingletonModelAdmin

from apps.catalog.admin import MultipleImageField
from apps.content import services
from apps.content.models import (
    Article,
    ArticlePhoto,
    ArticleVideo,
    GalleryAlbum,
    GalleryPhoto,
    News,
    Page,
    SiteSettings,
    UsefulLink,
)
from apps.content.resources import ArticleResource, NewsResource
from apps.core.admin import (
    AutoSlugAdminMixin,
    SortableAdminMixin,
    SortableTranslatedInline,
    TranslatedAdmin,
    image_preview,
)
from apps.core.imports import TableImportMixin


def upload_field() -> MultipleImageField:
    return MultipleImageField(
        label=_("Add photos"),
        required=False,
        help_text=_("Select several files at once; they are added after the existing photos."),
    )


@admin.register(SiteSettings)
class SiteSettingsAdmin(TranslatedAdmin, SingletonModelAdmin):
    fieldsets = [
        (_("Site"), {"fields": ["site_name", "tagline", "welcome", "hero_image", "hero_preview"]}),
        (
            _("Contacts"),
            {
                "fields": [
                    "owner_name",
                    "phones",
                    "email",
                    "address",
                    ("map_latitude", "map_longitude"),
                    "price_list",
                ]
            },
        ),
        (
            _("Links"),
            {
                "fields": [
                    "facebook_url",
                    "instagram_url",
                    "youtube_url",
                    "telegram_url",
                    "forum_url",
                ]
            },
        ),
        (
            _("Background"),
            {"fields": ["show_background", "background_image", "background_preview"]},
        ),
    ]
    readonly_fields = ["hero_preview", "background_preview"]

    @admin.display(description=_("preview"))
    def hero_preview(self, obj: SiteSettings) -> str:
        return image_preview(obj.hero.url if obj.hero_image else None, 320)

    @admin.display(description=_("preview"))
    def background_preview(self, obj: SiteSettings) -> str:
        return image_preview(obj.background.url if obj.background_image else None, 480)


class PublicationAdmin(AutoSlugAdminMixin, TableImportMixin, TranslatedAdmin):
    site_path = ""
    list_display = ["cover_thumbnail", "title", "published_at", "is_published"]
    list_display_links = ["cover_thumbnail", "title"]
    list_editable = ["is_published"]
    list_filter = ["is_published", "published_at"]
    search_fields = ["title_uk", "title_en", "slug"]
    date_hierarchy = "published_at"
    readonly_fields = ["created_at", "updated_at"]

    def view_on_site(self, obj: News | Article) -> str | None:
        visible = obj.is_published and obj.published_at <= timezone.localdate()
        return f"{settings.FRONTEND_URL}/{self.site_path}/{obj.slug}" if visible else None

    @admin.display(description=_("cover"))
    def cover_thumbnail(self, obj: News | Article) -> str:
        return image_preview(obj.cover_card.url if obj.cover else None, 60)


@admin.register(News)
class NewsAdmin(PublicationAdmin):
    site_path = "news"
    resource_classes = [NewsResource]
    fieldsets = [
        (None, {"fields": ["title", "slug", "published_at", "is_published", "cover"]}),
        (_("Text"), {"fields": ["body"]}),
        (_("Statistics"), {"fields": ["created_at", "updated_at"]}),
    ]


class ArticleAdminForm(forms.ModelForm):
    upload_photos = upload_field()

    class Meta:
        model = Article
        exclude: list[str] = []


class ArticlePhotoInline(SortableTranslatedInline):
    model = ArticlePhoto
    fields = ["preview", "image", "caption", "order"]
    readonly_fields = ["preview"]

    @admin.display(description=_("preview"))
    def preview(self, photo: ArticlePhoto) -> str:
        return image_preview(photo.thumb.url if photo.pk and photo.image else None)


class ArticleVideoInline(SortableTranslatedInline):
    model = ArticleVideo
    fields = ["youtube_url", "title", "order"]


@admin.register(Article)
class ArticleAdmin(PublicationAdmin):
    site_path = "articles"
    resource_classes = [ArticleResource]
    form = ArticleAdminForm
    inlines = [ArticlePhotoInline, ArticleVideoInline]
    list_display = ["cover_thumbnail", "title", "author", "published_at", "is_published"]
    fieldsets = [
        (None, {"fields": ["title", "slug", "author", "published_at", "is_published", "cover"]}),
        (_("Text"), {"fields": ["excerpt", "body"]}),
        (_("Photos"), {"fields": ["upload_photos"]}),
        (_("Statistics"), {"fields": ["created_at", "updated_at"]}),
    ]

    def save_related(self, request: HttpRequest, form, formsets, change) -> None:
        super().save_related(request, form, formsets, change)
        files = form.cleaned_data.get("upload_photos") or []
        if files:
            services.add_article_photos(form.instance, files)


@admin.register(UsefulLink)
class UsefulLinkAdmin(SortableAdminMixin, TranslatedAdmin):
    list_display = ["title", "url"]
    search_fields = ["title_uk", "title_en", "url"]


@admin.register(Page)
class PageAdmin(AutoSlugAdminMixin, TranslatedAdmin):
    list_display = ["title", "slug", "updated_at"]
    search_fields = ["title_uk", "title_en", "slug"]
    fields = ["title", "slug", "body"]

    def view_on_site(self, obj: Page) -> str | None:
        # The site has a route only for the About page.
        return f"{settings.FRONTEND_URL}/about" if obj.slug == Page.ABOUT_SLUG else None


class GalleryAlbumAdminForm(forms.ModelForm):
    upload_photos = upload_field()

    class Meta:
        model = GalleryAlbum
        exclude: list[str] = []


class GalleryPhotoInline(SortableTranslatedInline):
    model = GalleryPhoto
    fields = ["preview", "image", "caption", "order"]
    readonly_fields = ["preview"]

    @admin.display(description=_("preview"))
    def preview(self, photo: GalleryPhoto) -> str:
        return image_preview(photo.thumb.url if photo.pk and photo.image else None)


@admin.register(GalleryAlbum)
class GalleryAlbumAdmin(AutoSlugAdminMixin, SortableAdminMixin, TranslatedAdmin):
    form = GalleryAlbumAdminForm
    inlines = [GalleryPhotoInline]
    list_display = ["title", "date", "photo_count", "is_published"]
    list_editable = ["is_published"]
    search_fields = ["title_uk", "title_en", "slug"]
    fieldsets = [
        (None, {"fields": ["title", "slug", "description", "date", "is_published"]}),
        (_("Photos"), {"fields": ["upload_photos"]}),
    ]

    def view_on_site(self, obj: GalleryAlbum) -> str | None:
        return f"{settings.FRONTEND_URL}/gallery/{obj.slug}" if obj.is_published else None

    @admin.display(description=_("photos"))
    def photo_count(self, album: GalleryAlbum) -> int:
        return album.photos.count()

    def save_related(self, request: HttpRequest, form, formsets, change) -> None:
        super().save_related(request, form, formsets, change)
        files = form.cleaned_data.get("upload_photos") or []
        if files:
            services.add_album_photos(form.instance, files)
