"""
管线上下文 - 请求级状态与会话级状态管理

负责在整个在线推理管线中传递请求上下文，包括：
- 用户身份与权限掩码
- 会话状态（对话历史、证据锁定）
- Query Rewrite 结果
- 各阶段中间产物（检索结果、Rerank 分数、Evidence 分数等）

模型定义统一由 common.models 提供，此处 re-export 保持向后兼容。
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, ClassVar

from common.models import (
    AnswerGateResult,
    EvidenceGateResult,
    GenerationResult,
    QueryRewriteResult,
    RecallResult,
    RerankResult,
)
from common.release_contract import industrial_enabled, release_scope
from core.exceptions import InfrastructureError

logger = logging.getLogger(__name__)

__all__ = [
    "AnswerGateResult",
    "EvidenceGateResult",
    "GenerationResult",
    "QueryRewriteResult",
    "RecallResult",
    "RerankResult",
    "RequestContext",
    "SessionState",
]


@dataclass
class RequestContext:
    """
    请求级上下文 - 在整个管线中传递

    生命周期：单次请求
    用法：
        ctx = RequestContext(user_input="...", user_id="user_001")
        pipeline.process(ctx)
        # 结果存储在 ctx 的各阶段字段中
    """

    # === 输入 ===
    request_id: str = field(default_factory=lambda: str(uuid.uuid4())[:12])
    user_input: str = ""
    image_path: str | None = None
    session_id: str | None = None
    timestamp: float = field(default_factory=time.time)

    # === 用户身份 ===
    user_id: str = ""
    user_role_mask: int = 0
    user_dept_mask: int = 0

    # === Query Rewrite ===
    rewrite_result: QueryRewriteResult | None = None

    # === 检索阶段 ===
    recall_results: list[RecallResult] = field(default_factory=list)
    union_recall_set: list[RecallResult] = field(default_factory=list)
    retrieval_agreement_score: float = 0.0
    #: Typed payload of the graph retrieval path.
    #:
    #: The graph path returns *structured* facts and rule verdicts. They are
    #: deliberately kept out of ``recall_results``: the flat list is ranked by
    #: the CrossEncoder, and a rule verdict or a graph path must not be
    #: dropped or reordered by that ranking. The typed payload travels beside
    #: it and is validated against the same evidence by the gates.
    #:
    #: It is populated from the *return value* of
    #: ``ParallelRecallManager.execute()`` for this request only. It is never
    #: read from a shared manager attribute, so a request can never observe
    #: another request's graph facts.
    graph_result: Any | None = None
    #: Which graph query type was routed for this request, if any.
    graph_query_type: str | None = None

    # === Rerank 阶段 ===
    rerank_results: list[RerankResult] = field(default_factory=list)

    # === 检索证据注入信号扫描（retrieval/injection_scan.py） ===
    # These fields record per-request outcomes, not persistent document labels.
    injection_signatures_hit: list[str] = field(default_factory=list)
    injection_scanned: int = 0
    injection_quarantined_doc_ids: list[str] = field(default_factory=list)
    injection_downweighted_doc_ids: list[str] = field(default_factory=list)
    injection_flagged_doc_ids: list[str] = field(default_factory=list)
    injection_refused: bool = False
    #: Runtime provenance of the CrossEncoder stage for THIS request, written by
    #: ``CrossEncoderEnsemble.rerank``. ``cross_encoder`` means real inference
    #: ran; ``deterministic_fallback`` means it degraded; ``not_run`` means no
    #: candidates reached it. ``None`` means the stage was never reached. This is
    #: an observation, so it outranks any filesystem precheck when reporting.
    ce_stage_provenance: str | None = None
    ce_stage_fallback_reason: str | None = None

    # === Evidence Gate ===
    evidence_result: EvidenceGateResult | None = None

    # === 生成阶段 ===
    generation_result: GenerationResult | None = None
    max_output_tokens: int = 512
    evidence_locked_doc_ids: list[str] = field(default_factory=list)

    # === Answer Gate ===
    answer_gate_result: AnswerGateResult | None = None

    # === 最终输出 ===
    final_response: str = ""
    #: Set when the pipeline must answer with a specific HTTP status instead of a
    #: 200 + body (e.g. P2 overload → 503). It is a ``JSONResponse``-compatible
    #: ``(status_code, content)`` pair rather than a string, because assigning a
    #: ``JSONResponse`` to ``final_response`` would be re-validated against
    #: ``QueryResponse.answer: str`` and surface as a 500 — turning a documented
    #: 503 into an opaque server error.
    http_status_override: tuple[int, dict] | None = None

    # === 性能指标 ===
    stage_timings: dict[str, float] = field(default_factory=dict)
    kv_pressure_at_entry: float = 0.0
    cache_hit_level: str | None = None  # L1 / L2 / MISS
    prefix_cache_hit: bool | None = None  # vLLM Prefix Cache 命中标记
    kv_cache_utilization: float = 0.0  # vLLM KV Cache 利用率（0.0~1.0）

    # === 降级标记 ===
    degraded: bool = False
    fallback_reason: str | None = None

    # === A/B 实验（PRD §12.2） ===
    ab_experiment: str | None = None
    ab_variant: str | None = None

    # === BLIP 在线触发（PRD §6） ===
    blip_triggered: bool = False

    # === CLIP 异步/贡献度指标（PRD §4.5 / GAP-20） ===
    clip_use: bool = False  # CLIP 是否被激活（图像 query 标记）
    clip_top_k: int = 0  # CLIP 召回 top_k（50=全量, 20=降级, 0=跳过）
    clip_sync_timeout: bool = False  # CLIP 同步召回是否超时
    clip_async_hit: bool = False  # CLIP 异步补充召回是否命中
    clip_contribution_ratio: float = 0.0  # CLIP 来源文档在 Rerank Top-K 中的占比

    def record_timing(self, stage: str, duration_ms: float):
        """记录各阶段延迟"""
        self.stage_timings[stage] = duration_ms

    def get_total_latency_ms(self) -> float:
        if "total" in self.stage_timings:
            return float(self.stage_timings["total"])
        return sum(v for k, v in self.stage_timings.items() if k != "total")


def _get_redis_session_client():
    """惰性初始化 Redis 会话存储客户端。Redis 不可用时返回 None。"""
    try:
        redis_pw = os.environ.get("REDIS_PASSWORD") or os.environ.get("REDIS_CACHE_PASSWORD", "")
        if not redis_pw:
            return None
        import redis as _redis

        client = _redis.Redis(
            host=os.environ.get("REDIS_CACHE_HOST", "localhost"),
            port=int(os.environ.get("REDIS_CACHE_PORT", 6379)),
            db=int(os.environ.get("REDIS_CACHE_DB", 0)),
            password=redis_pw,
            decode_responses=True,
            socket_connect_timeout=1,
        )
        client.ping()
        logger.info("Redis 会话存储客户端已连接")
        return client
    except Exception:
        return None


# 模块级 Redis 会话客户端（惰性初始化，最多尝试一次）
_redis_client = None
_redis_client_lock = threading.Lock()


def _get_redis_client():
    global _redis_client
    if _redis_client is None:
        with _redis_client_lock:
            if _redis_client is None:
                _redis_client = _get_redis_session_client()
    return _redis_client


@dataclass
class SessionState:
    """
    会话级状态 - 多轮对话管理

    生命周期：用户会话（由 session_id 关联）
    用法：
        state = SessionState.get_or_create(session_id)
        state.add_round(user_input, response)
        state.lock_evidence(doc_ids)
    """

    session_id: str
    #: The principal that owns this session. A ``session_id`` is caller-supplied
    #: and therefore guessable, so it cannot be the only key: without an owner
    #: axis any principal holding the same id would read another principal's
    #: ``dialog_rounds`` and ``locked_doc_ids`` — including answers synthesised
    #: from documents that principal's role/dept mask alone could read. The
    #: document-level RBAC filters never see session state, so this is the only
    #: control that closes that path.
    owner_id: str = ""
    access_scope: str = ""
    dialog_rounds: list[dict] = field(default_factory=list)  # [{user_input, response, rewrite}]
    max_rounds: int = 6  # readme 4.4: 最近6轮
    locked_doc_ids: list[str] = field(default_factory=list)  # 证据锁定
    last_rewrite_result: QueryRewriteResult | None = None
    async_clip_results: list[RecallResult] = field(default_factory=list)  # 异步 CLIP 预热结果
    created_at: float = field(default_factory=time.time)

    # 会话级缓存（全局管理）
    _sessions: ClassVar[dict[str, SessionState]] = {}
    _sessions_lock: ClassVar[threading.Lock] = threading.Lock()

    _SESSION_REDIS_TTL = 7200  # Redis 中会话过期时间（2 小时）
    _SESSION_SCHEMA_VERSION = 1  # Redis payload schema version（用于兼容/降级判断）

    def add_round(self, user_input: str, response: str, rewrite: QueryRewriteResult | None = None):
        """添加一轮对话"""
        self.dialog_rounds.append(
            {
                "user_input": user_input,
                "response": response,
                "rewrite": rewrite,
            }
        )
        # FIFO 保持最近 N 轮
        if len(self.dialog_rounds) > self.max_rounds:
            self.dialog_rounds = self.dialog_rounds[-self.max_rounds :]
        self.last_rewrite_result = rewrite
        self._persist_to_redis()

    def lock_evidence(self, doc_ids: list[str]):
        """证据锁定 - 续写时禁止重新检索"""
        self.locked_doc_ids = doc_ids
        self._persist_to_redis()

    def get_recent_queries(self, n: int = 6) -> list[str]:
        """获取最近 n 轮的用户查询"""
        return [r["user_input"] for r in self.dialog_rounds[-n:]]

    def store_async_clip_result(self, results: list[RecallResult]):
        """存储异步 CLIP 补充召回结果，并同步持久化（跨 worker 可见）。"""
        self.async_clip_results = list(results)
        self._persist_to_redis()

    @staticmethod
    def _dump_rewrite(rewrite: QueryRewriteResult | dict | None) -> dict | None:
        if rewrite is None:
            return None
        if isinstance(rewrite, QueryRewriteResult):
            return rewrite.model_dump(mode="json")
        if isinstance(rewrite, dict):
            return rewrite
        return None

    @staticmethod
    def _load_rewrite(data: QueryRewriteResult | dict | None) -> QueryRewriteResult | None:
        if not data:
            return None
        if isinstance(data, QueryRewriteResult):
            return data
        try:
            return QueryRewriteResult.model_validate(data)
        except Exception:
            return None

    @classmethod
    def _dump_recall(cls, result: RecallResult | dict) -> dict:
        if isinstance(result, RecallResult):
            return result.model_dump(mode="json")
        return result if isinstance(result, dict) else {}

    @classmethod
    def _load_recall(cls, data: dict) -> RecallResult | None:
        if isinstance(data, RecallResult):
            return data
        try:
            return RecallResult.model_validate(data)
        except Exception:
            return None

    def _to_dict(self) -> dict:
        """序列化为 JSON-safe dict（用于 Redis 存储）。

        Pydantic 对象必须经 ``model_dump(mode="json")`` 转换，否则
        ``json.dumps`` 会抛 TypeError，导致持久化静默失败。
        """
        return {
            "schema_version": self._SESSION_SCHEMA_VERSION,
            "session_id": self.session_id,
            "owner_id": self.owner_id,
            "access_scope": self.access_scope,
            "max_rounds": self.max_rounds,
            "created_at": self.created_at,
            "locked_doc_ids": list(self.locked_doc_ids),
            "last_rewrite_result": self._dump_rewrite(self.last_rewrite_result),
            "dialog_rounds": [
                {
                    "user_input": round_.get("user_input", ""),
                    "response": round_.get("response", ""),
                    "rewrite": self._dump_rewrite(round_.get("rewrite")),
                }
                for round_ in self.dialog_rounds
            ],
            "async_clip_results": [self._dump_recall(result) for result in self.async_clip_results],
        }

    @classmethod
    def _from_dict(cls, data: dict) -> SessionState:
        """从 dict 反序列化（从 Redis 读取），重建 Pydantic 对象。"""
        session = cls(
            session_id=data["session_id"],
            owner_id=str(data.get("owner_id", "")),
            access_scope=str(data.get("access_scope", "")),
            max_rounds=data.get("max_rounds", 6),
            locked_doc_ids=list(data.get("locked_doc_ids", [])),
            created_at=data.get("created_at", time.time()),
        )
        session.last_rewrite_result = cls._load_rewrite(data.get("last_rewrite_result"))
        session.dialog_rounds = [
            {
                "user_input": round_.get("user_input", ""),
                "response": round_.get("response", ""),
                "rewrite": cls._load_rewrite(round_.get("rewrite")),
            }
            for round_ in data.get("dialog_rounds", [])
            if isinstance(round_, dict)
        ]
        session.async_clip_results = [
            result
            for result in (cls._load_recall(item) for item in data.get("async_clip_results", []))
            if result is not None
        ]
        return session

    @staticmethod
    def _publish_redis_degraded(degraded: bool) -> None:
        """把真实的 Redis 降级状态发布到指标系统。

        告警规则读的就是这个值，因此它必须由真实降级路径设置。如果只在采集器里
        预置成 0，`RagRedisDegraded` 永远不可能触发，也就无法区分「Redis 正常」
        与「Redis 正常但这个 hook 从未接上」。
        """
        try:
            from api.routes import get_metrics

            get_metrics().set_redis_degraded(degraded)
        except Exception as exc:  # pragma: no cover - defensive
            logger.debug("could not publish redis degradation state: %s", exc)

    def _persist_to_redis(self):
        """将当前会话状态写入 Redis（异步静默失败）。"""
        if self.access_scope and not self.owner_id:
            return  # Anonymous requests must not persist shared dialogue.
        try:
            client = _get_redis_client()
            if client is None:
                if industrial_enabled():
                    raise RuntimeError("Redis unavailable")
                self._publish_redis_degraded(True)
                return
            key = self._redis_key()
            client.setex(key, self._SESSION_REDIS_TTL, json.dumps(self._to_dict()))
        except Exception as exc:
            logger.debug("会话 Redis 持久化失败（降级内存）: %s", exc)
            self._publish_redis_degraded(True)
            if industrial_enabled():
                raise InfrastructureError("Session write unavailable", service="redis") from exc

    @staticmethod
    def _key_for(session_id: str, owner_id: str, access_scope: str) -> str:
        # The v2 namespace is reserved; legacy unowned internal callers retain
        # their old keys except when those keys would enter that namespace.
        if not owner_id and not access_scope and not session_id.startswith("v2:"):
            return session_id
        raw = json.dumps([owner_id, session_id, access_scope], ensure_ascii=False, separators=(",", ":"))
        return "v2:" + hashlib.sha256(raw.encode()).hexdigest()

    def _storage_key(self) -> str:
        return self._key_for(self.session_id, self.owner_id, self.access_scope)

    @staticmethod
    def scope_fingerprint(role_mask: int, dept_mask: int, epoch: str) -> str:
        raw = json.dumps([role_mask, dept_mask, release_scope(epoch)], separators=(",", ":"))
        return hashlib.sha256(raw.encode()).hexdigest()

    @classmethod
    def for_identity(
        cls, session_id: str | None, owner_id: str, role_mask: int, dept_mask: int, epoch: str
    ) -> SessionState:
        """Only reuse history within the current principal/permission/epoch scope."""
        scope = cls.scope_fingerprint(role_mask, dept_mask, epoch)
        if not owner_id or not session_id:
            return cls(session_id=session_id or "", access_scope=scope)
        return cls.get_or_create(session_id, owner_id=owner_id, access_scope=scope)

    def _redis_key(self) -> str:
        return f"session:{self._storage_key()}"

    @classmethod
    def get_or_create(cls, session_id: str, owner_id: str = "", *, access_scope: str = "") -> SessionState:
        """获取或创建会话状态（优先 Redis，兜底内存）。

        ``owner_id`` scopes the lookup to the calling principal. Presenting a
        ``session_id`` that another principal created yields a **new, empty**
        session for the caller instead of the foreign one — fail-closed, not an
        error, so the API contract is unchanged and the leak is closed by
        construction rather than by rejecting the request.
        """
        key = cls._key_for(session_id, owner_id, access_scope)
        # 尝试从 Redis 读取
        redis_session = cls._try_get_redis(session_id, owner_id, access_scope)
        if redis_session is not None:
            return redis_session

        if industrial_enabled():
            return cls(session_id=session_id, owner_id=owner_id, access_scope=access_scope)

        # Redis 不可用或未找到，使用内存存储
        with cls._sessions_lock:
            existing = cls._sessions.get(key)
            if existing is None or (existing.owner_id, existing.session_id, existing.access_scope) != (
                owner_id,
                session_id,
                access_scope,
            ):
                new_session = cls(session_id=session_id, owner_id=owner_id, access_scope=access_scope)
                cls._sessions[key] = new_session
                # 新创建的会话写入 Redis 预热
                new_session._persist_to_redis()
            return cls._sessions[key]

    @classmethod
    def _try_get_redis(cls, session_id: str, owner_id: str = "", access_scope: str = "") -> SessionState | None:
        """尝试从 Redis 获取会话。Redis 不可用或未找到时返回 None。"""
        try:
            client = _get_redis_client()
            if client is None:
                if industrial_enabled():
                    raise RuntimeError("Redis unavailable")
                cls._publish_redis_degraded(True)
                return None
            redis_key = f"session:{cls._key_for(session_id, owner_id, access_scope)}"
            raw = client.get(redis_key)
            if raw is None:
                # A cache miss is not a degradation: Redis answered.
                cls._publish_redis_degraded(False)
                return None
            data = json.loads(raw)
            if data.get("schema_version") != cls._SESSION_SCHEMA_VERSION:
                logger.debug("Redis 会话 schema 不兼容，忽略并降级: %s", redis_key)
                return None
            # Reject absent provenance instead of reconstructing it from defaults.
            if (data.get("owner_id"), data.get("session_id"), data.get("access_scope")) != (
                owner_id,
                session_id,
                access_scope,
            ):
                logger.debug("Redis session identity/scope mismatch; ignoring payload")
                return None
            session = cls._from_dict(data)
            # 刷新 TTL
            client.expire(redis_key, cls._SESSION_REDIS_TTL)
            cls._publish_redis_degraded(False)
            return session
        except Exception as exc:
            logger.debug("Redis 会话读取失败，降级内存: %s", exc)
            cls._publish_redis_degraded(True)
            if industrial_enabled():
                raise InfrastructureError("Session read unavailable", service="redis") from exc
            return None

    @classmethod
    def cleanup_expired(cls, max_age_seconds: int = 3600):
        """清理过期会话（优先 Redis，兜底内存）。"""
        now = time.time()

        # Redis 清理：由 Redis 的 TTL 自动处理，不做额外操作
        try:
            client = _get_redis_client()
            if client is not None:
                # Redis 会话已有 TTL，但此处可以尝试清理半过期的 key
                cursor = 0
                while True:
                    cursor, keys = client.scan(cursor=cursor, match="session:*", count=100)
                    for key in keys:
                        raw = client.get(key)
                        if raw:
                            try:
                                data = json.loads(raw)
                                if now - data.get("created_at", 0) > max_age_seconds:
                                    client.delete(key)
                            except Exception:
                                client.delete(key)
                    if cursor == 0:
                        break
        except Exception as exc:
            logger.debug("Redis 过期会话清理跳过: %s", exc)

        # 内存清理
        with cls._sessions_lock:
            expired = [sid for sid, s in cls._sessions.items() if now - s.created_at > max_age_seconds]
            for sid in expired:
                del cls._sessions[sid]
