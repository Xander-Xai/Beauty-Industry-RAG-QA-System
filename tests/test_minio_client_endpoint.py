"""MINIO_ENDPOINT environment override contract (Ticket 06)."""

from __future__ import annotations

import importlib
import os


def _restore(monkeypatch, original):
    if original is None:
        monkeypatch.delenv("MINIO_ENDPOINT", raising=False)
    else:
        monkeypatch.setenv("MINIO_ENDPOINT", original)
    import common.minio_client as minio_client

    importlib.reload(minio_client)


def test_minio_endpoint_reads_environment(monkeypatch):
    import common.minio_client as minio_client

    original = os.environ.get("MINIO_ENDPOINT")
    monkeypatch.setenv("MINIO_ENDPOINT", "env-minio:9000")
    try:
        reloaded = importlib.reload(minio_client)
        assert reloaded.MINIO_ENDPOINT == "env-minio:9000"
    finally:
        _restore(monkeypatch, original)


def test_blank_minio_endpoint_falls_back_to_config(monkeypatch):
    import common.minio_client as minio_client
    from common.config import get_config_dict

    original = os.environ.get("MINIO_ENDPOINT")
    monkeypatch.setenv("MINIO_ENDPOINT", "")
    try:
        reloaded = importlib.reload(minio_client)
        expected = get_config_dict().get("minio", {}).get("endpoint", "minio:9000")
        assert reloaded.MINIO_ENDPOINT == expected
    finally:
        _restore(monkeypatch, original)
