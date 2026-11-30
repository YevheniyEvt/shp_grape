"""API views of the core app."""

import hmac

from django.conf import settings
from django.http import Http404
from django.utils import translation
from django.views.i18n import JSONCatalog
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core import monitoring, services


class HealthView(APIView):
    """Report service status, database connectivity and the deployed version."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(
        responses=inline_serializer(
            name="Health",
            fields={
                "status": serializers.CharField(),
                "database": serializers.CharField(),
                "version": serializers.CharField(),
            },
        )
    )
    def get(self, request: Request) -> Response:
        health = services.check_health()
        return Response(
            {"status": health.status, "database": health.database, "version": health.version},
            status=status.HTTP_200_OK if health.is_healthy else status.HTTP_503_SERVICE_UNAVAILABLE,
        )


class LanguagesView(APIView):
    """List the site languages for the language switcher."""

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(
        responses=inline_serializer(
            name="Language",
            many=True,
            fields={
                "code": serializers.CharField(),
                "name": serializers.CharField(),
                "is_default": serializers.BooleanField(),
            },
        )
    )
    def get(self, request: Request) -> Response:
        return Response(services.get_languages())


class TranslationCatalogView(JSONCatalog):
    """
    Return the compiled `djangojs` catalog (frontend UI strings) for a language.

    Translations come from `locale/<lang>/LC_MESSAGES/djangojs.po` (compiled to `.mo`).
    Only project packages are included, so Django admin JS strings are not shipped.
    """

    domain = "djangojs"
    packages = ["apps.core"]

    def get(self, request, *args, **kwargs):
        lang = kwargs.pop("lang")
        if not services.is_supported_language(lang):
            raise Http404("Unsupported language")
        with translation.override(lang):
            return super().get(request, *args, **kwargs)


class SentryWebhookView(APIView):
    """
    Relay Sentry alerts (mostly frontend errors) to the service Telegram chat.

    Protected by the shared secret in the `X-Webhook-Secret` header; answers 404 while
    `SENTRY_WEBHOOK_SECRET` is not configured.
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(exclude=True)
    def post(self, request: Request) -> Response:
        secret = settings.SENTRY_WEBHOOK_SECRET
        if not secret:
            raise Http404
        given = request.headers.get("X-Webhook-Secret", "")
        if not hmac.compare_digest(given.encode(), secret.encode()):
            return Response(status=status.HTTP_403_FORBIDDEN)
        alert = monitoring.sentry_webhook_alert(
            request.data if isinstance(request.data, dict) else {}
        )
        if alert:
            text, level, key = alert
            monitoring.send_ops_alert(text, level, dedup_key=key)
        return Response(status=status.HTTP_204_NO_CONTENT)
