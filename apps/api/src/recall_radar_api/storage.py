"""Tenant-scoped object-key rules shared by browser, workers, and future AI tools."""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import cast
from uuid import UUID

import boto3  # type: ignore[import-untyped]
from botocore.client import Config  # type: ignore[import-untyped]

from recall_radar_api.config import Settings


class ObjectKeyDenied(ValueError):
    """An object key does not belong to the authenticated organization."""


class TenantObjectStorage:
    """S3-compatible storage gateway with tenant authorization kept outside the SDK.

    The SDK credentials never leave the service. A browser receives only a
    short-lived URL after application authorization has validated the object
    key against the verified tenant context.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def _client(self, endpoint_url: str):  # type: ignore[no-untyped-def]
        return boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=self._settings.s3_access_key,
            aws_secret_access_key=self._settings.s3_secret_key,
            region_name="us-east-1",
            config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
        )

    def ensure_bucket(self) -> None:
        client = self._client(self._settings.s3_endpoint_url)
        try:
            client.head_bucket(Bucket=self._settings.s3_bucket_name)
        except Exception:
            client.create_bucket(Bucket=self._settings.s3_bucket_name)

    def put_bytes(
        self, object_key: str, content: bytes, content_type: str = "application/octet-stream"
    ) -> None:
        self.ensure_bucket()
        self._client(self._settings.s3_endpoint_url).put_object(
            Bucket=self._settings.s3_bucket_name,
            Key=object_key,
            Body=content,
            ContentType=content_type,
        )

    def presign_download(self, object_key: str) -> str:
        return cast(
            str,
            self._client(self._settings.s3_public_endpoint_url).generate_presigned_url(
                "get_object",
                Params={"Bucket": self._settings.s3_bucket_name, "Key": object_key},
                ExpiresIn=self._settings.s3_presign_ttl_seconds,
                HttpMethod="GET",
            ),
        )

    def get_bytes(self, object_key: str) -> bytes:
        response = self._client(self._settings.s3_endpoint_url).get_object(
            Bucket=self._settings.s3_bucket_name, Key=object_key
        )
        return cast(bytes, response["Body"].read())


def build_tenant_object_key(organization_id: UUID, relative_path: str) -> str:
    path = PurePosixPath(relative_path)
    if path.is_absolute() or ".." in path.parts or str(path) in {"", "."}:
        raise ObjectKeyDenied("invalid tenant-relative object path")
    return f"organizations/{organization_id}/{path.as_posix()}"


def authorize_tenant_object_key(organization_id: UUID, object_key: str) -> str:
    path = PurePosixPath(object_key)
    parts = path.parts
    if len(parts) < 3 or parts[0] != "organizations" or ".." in parts or path.is_absolute():
        raise ObjectKeyDenied("invalid object key")
    try:
        key_organization_id = UUID(parts[1])
    except ValueError as error:
        raise ObjectKeyDenied("invalid object key") from error
    if key_organization_id != organization_id:
        raise ObjectKeyDenied("object is outside the authenticated organization")
    return path.as_posix()
