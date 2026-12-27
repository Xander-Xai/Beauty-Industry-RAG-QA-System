"""Exercise the media URL adapter against a disposable real MinIO bucket."""

from __future__ import annotations

import io
import os
import urllib.request
import uuid

import pytest

from common import minio_client

pytestmark = [pytest.mark.integration, pytest.mark.runtime]


def _enabled() -> bool:
    return os.environ.get("RUN_RUNTIME_VALIDATION") == "1" and bool(os.environ.get("VALIDATION_MINIO_ENDPOINT"))


@pytest.mark.skipif(not _enabled(), reason="set RUN_RUNTIME_VALIDATION=1 and VALIDATION_MINIO_ENDPOINT")
def test_media_adapter_reads_real_minio_object_via_short_lived_signed_url(monkeypatch):
    endpoint = os.environ["VALIDATION_MINIO_ENDPOINT"]
    access_key = os.environ["VALIDATION_MINIO_ACCESS_KEY"]
    secret_key = os.environ["VALIDATION_MINIO_SECRET_KEY"]
    bucket = f"rag-runtime-{uuid.uuid4().hex[:16]}"
    monkeypatch.setattr(minio_client, "MINIO_ENDPOINT", endpoint)
    monkeypatch.setattr(minio_client, "MINIO_ACCESS_KEY", access_key)
    monkeypatch.setattr(minio_client, "MINIO_SECRET_KEY", secret_key)
    monkeypatch.setattr(minio_client, "MINIO_BUCKET", bucket)
    monkeypatch.setattr(minio_client, "MINIO_URL_TTL", 60)

    adapter = minio_client.MinioClient()
    assert adapter.is_available
    object_body = b"disposable integration fixture; not enterprise data"
    object_key = "media/runtime-smoke"
    adapter._client.put_object(
        bucket,
        object_key,
        io.BytesIO(object_body),
        length=len(object_body),
        content_type="text/plain",
    )
    try:
        signed_url = adapter.get_presigned_url("runtime-smoke")
        # This URL is returned by the test's own disposable local MinIO service.
        with urllib.request.urlopen(signed_url, timeout=10) as response:  # noqa: S310
            assert response.status == 200
            assert response.read() == object_body
    finally:
        adapter._client.remove_object(bucket, object_key)
        adapter._client.remove_bucket(bucket)
