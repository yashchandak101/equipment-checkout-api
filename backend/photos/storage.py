"""Pictures live in S3, or in anything that speaks the same language, such as SeaweedFS or R2.

Phones upload straight to it with an address that we sign. So a large file never passes
through the API, and never holds one of its few threads.
"""

from functools import lru_cache
from typing import TYPE_CHECKING

import boto3
from botocore.config import Config
from django.conf import settings

if TYPE_CHECKING:
    from types_boto3_s3 import S3Client
    from types_boto3_s3.type_defs import ObjectIdentifierTypeDef

    from .models import Photo

UPLOAD_WITHIN = 15 * 60
# Long enough to look at a page, short enough that a copied address soon stops working.
SHOWN_FOR = 60 * 60


@lru_cache(maxsize=2)
def client(endpoint: str | None) -> S3Client:
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name=settings.AWS_REGION,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path" if endpoint else "virtual"},
            connect_timeout=2,
            read_timeout=10,
            retries={"max_attempts": 2, "mode": "standard"},
        ),
    )


def ours() -> S3Client:
    return client(settings.S3_ENDPOINT_URL)


def theirs() -> S3Client:
    """Signs addresses for browsers and phones, which may reach the storage by another name."""
    return client(settings.S3_PUBLIC_URL)


def key_of(photo: Photo, size: str) -> str:
    """Everything of one company starts with the same prefix, so it can be erased at once."""
    return f"{photo.company_id}/{photo.pk}/{size}"


def upload_address(photo: Photo, content_type: str, size: int) -> str:
    """The type and the exact size are part of the signature, so nothing else gets in."""
    return theirs().generate_presigned_url(
        "put_object",
        Params={
            "Bucket": settings.PHOTOS_BUCKET,
            "Key": key_of(photo, "original"),
            "ContentType": content_type,
            "ContentLength": size,
        },
        ExpiresIn=UPLOAD_WITHIN,
    )


def address_of(photo: Photo, size: str) -> str:
    return theirs().generate_presigned_url(
        "get_object",
        Params={"Bucket": settings.PHOTOS_BUCKET, "Key": key_of(photo, size)},
        ExpiresIn=SHOWN_FOR,
    )


def read(photo: Photo, size: str) -> bytes | None:
    try:
        found = ours().get_object(Bucket=settings.PHOTOS_BUCKET, Key=key_of(photo, size))
    except ours().exceptions.NoSuchKey:
        return None
    return found["Body"].read()


def write(photo: Photo, size: str, content: bytes, content_type: str) -> None:
    ours().put_object(
        Bucket=settings.PHOTOS_BUCKET,
        Key=key_of(photo, size),
        Body=content,
        ContentType=content_type,
    )


def forget(photo: Photo, size: str) -> None:
    ours().delete_object(Bucket=settings.PHOTOS_BUCKET, Key=key_of(photo, size))


def erase(prefix: str) -> None:
    pages = ours().get_paginator("list_objects_v2")
    for page in pages.paginate(Bucket=settings.PHOTOS_BUCKET, Prefix=prefix):
        found: list[ObjectIdentifierTypeDef] = [
            {"Key": item["Key"]} for item in page.get("Contents", [])
        ]
        if found:
            ours().delete_objects(Bucket=settings.PHOTOS_BUCKET, Delete={"Objects": found})
