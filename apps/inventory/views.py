"""Public API of the inventory: the sales windows banner and back-in-stock requests."""

from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.views import PublicAPIMixin
from apps.inventory import selectors, services
from apps.inventory.serializers import SalesWindowSerializer, StockNotificationCreateSerializer
from apps.orders.views import ThrottledFormMixin, request_language


class SalesWindowListView(PublicAPIMixin, generics.ListAPIView):
    """Sales windows that are open or upcoming, the nearest first (for the site banner)."""

    serializer_class = SalesWindowSerializer
    pagination_class = None

    def get_queryset(self):
        return selectors.current_windows()


class StockNotificationCreateView(ThrottledFormMixin, APIView):
    """Ask to be emailed once when a product is back in stock."""

    throttle_scope = "forms"

    @extend_schema(request=StockNotificationCreateSerializer, responses={201: None})
    def post(self, request: Request) -> Response:
        serializer = StockNotificationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        services.subscribe(data["product"], data["email"], request_language())
        return Response(status=status.HTTP_201_CREATED)
