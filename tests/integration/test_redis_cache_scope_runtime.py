"""Verify role/dept L2 cache isolation against a real disposable Redis."""

from __future__ import annotations

import os

import pytest

from auth.user_store import DEPARTMENTS, ROLES
from cache.redis_cache import RedisCache

pytestmark = [pytest.mark.integration, pytest.mark.runtime]


def _enabled() -> bool:
    return os.environ.get("RUN_RUNTIME_VALIDATION") == "1"


@pytest.mark.skipif(not _enabled(), reason="set RUN_RUNTIME_VALIDATION=1 to run real runtime validation")
def test_real_redis_cache_partition_rejects_other_permission_scope(monkeypatch):
    host = os.environ.get("VALIDATION_REDIS_HOST", "127.0.0.1")
    port = int(os.environ.get("VALIDATION_REDIS_PORT", "6379"))
    password = os.environ.get("VALIDATION_REDIS_PASSWORD")
    db = int(os.environ.get("VALIDATION_REDIS_DB", "14"))
    monkeypatch.setattr(
        "cache.redis_cache.config",
        {
            "cache_config": {"l1_max_entries": 10, "l1_ttl_seconds": 30, "l2_ttl_seconds": 60},
            "redis": {
                "cache": {
                    "host": host,
                    "port": port,
                    "db": db,
                    "password": password,
                }
            },
        },
    )
    cache = RedisCache()
    assert cache.enabled

    logical_key = "runtime-permission-isolation"
    rd_role, rd_dept = ROLES["rd"], DEPARTMENTS["rd_dept"]
    sales_role, sales_dept = ROLES["sales"], DEPARTMENTS["sales_dept"]
    cache.set(logical_key, {"source": "rd-only"}, rd_role, rd_dept)

    assert cache.get(logical_key, rd_role, rd_dept) == {"source": "rd-only"}
    assert cache.get(logical_key, sales_role, sales_dept) is None
    assert cache.compute_cache_key("query", knowledge_version_epoch="epoch-a") != cache.compute_cache_key(
        "query", knowledge_version_epoch="epoch-b"
    )
