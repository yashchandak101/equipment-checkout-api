from typing import Any

from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from common.errors import REFUSAL
from common.views import valid
from companies.access import access_of, requires
from companies.roles import Can
from core.models import Asset
from core.views import ManagedList

from . import services
from .models import Rack, Spot
from .serializers import HangInput, RackSerializer, SpotSerializer


class RackViewSet(ManagedList):
    """The racks in the storeroom, and what belongs on them. Everyone sees them. What an item is
    called and who has it is on the board."""

    queryset = Rack.objects.prefetch_related("spots")
    serializer_class = RackSerializer

    def perform_update(self, serializer: Any) -> None:
        rack, new = serializer.instance, serializer.validated_data
        with transaction.atomic():
            services.check_size(rack, new.get("rows", rack.rows), new.get("columns", rack.columns))
            super().perform_update(serializer)

    @extend_schema(request=None, responses={201: RackSerializer(many=True), 409: REFUSAL})
    @action(detail=False, methods=["post"], url_path="set-up")
    def set_up(self, request: Request) -> Response:
        """One rack for every category, with everything in it. Only while there are none."""
        services.set_up(access_of(request).company_id)
        racks = self.get_serializer(self.get_queryset(), many=True)
        return Response(racks.data, status=status.HTTP_201_CREATED)


class SpotView(APIView):
    permission_classes = [requires(Can.MANAGE_ASSETS)]

    def item(self, request: Request, asset_id: int) -> Asset:
        return get_object_or_404(Asset, pk=asset_id, company_id=access_of(request).company_id)

    @extend_schema(request=HangInput, responses={200: SpotSerializer, 409: REFUSAL})
    def put(self, request: Request, asset_id: int) -> Response:
        """Says where an item belongs. If something else hangs there, the two swap places."""
        asset = self.item(request, asset_id)
        place = valid(HangInput, request)
        rack = get_object_or_404(Rack, pk=place["rack"], company_id=asset.company_id)
        spot = services.hang(asset, rack, place["row"], place["column"])
        return Response(SpotSerializer(spot).data)

    @extend_schema(responses={204: None})
    def delete(self, request: Request, asset_id: int) -> Response:
        """It doesn't belong anywhere any more."""
        Spot.objects.filter(asset=self.item(request, asset_id)).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
