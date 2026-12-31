from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from common import storage
from common.views import valid
from companies.access import access_of

from .models import Photo
from .serializers import PhotoInput, PhotoUploadSerializer


class PhotoView(APIView):
    throttle_scope = "photo"

    @extend_schema(request=PhotoInput, responses={201: PhotoUploadSerializer})
    def post(self, request: Request) -> Response:
        """Gives you an address to upload one photo to. Then send its ID with the return."""
        data = valid(PhotoInput, request)
        access = access_of(request)
        photo = Photo.objects.create(company_id=access.company_id, added_by=access.person)
        address = storage.upload_address(photo.key("original"), data["content_type"], data["size"])
        answer = PhotoUploadSerializer({"id": photo.pk, "upload_url": address})
        return Response(answer.data, status=status.HTTP_201_CREATED)
