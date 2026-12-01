"""Importable and exportable tables of the content app."""

from django.utils.translation import gettext_lazy

from apps.content.models import Article, News
from apps.core.imports import TableResource
from apps.core.revalidation import CONTENT


class NewsResource(TableResource):
    revalidate_tag = CONTENT

    class Meta(TableResource.Meta):
        model = News
        name = gettext_lazy("News")
        fields = (
            "slug",
            "title_uk",
            "title_en",
            "published_at",
            "is_published",
            "body_uk",
            "body_en",
        )


class ArticleResource(TableResource):
    revalidate_tag = CONTENT

    class Meta(TableResource.Meta):
        model = Article
        name = gettext_lazy("Articles")
        fields = (
            "slug",
            "title_uk",
            "title_en",
            "author_uk",
            "author_en",
            "published_at",
            "is_published",
            "excerpt_uk",
            "excerpt_en",
            "body_uk",
            "body_en",
        )
