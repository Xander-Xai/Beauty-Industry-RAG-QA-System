"""
并行多路召回管理器（readme 7.1 节）

设计：动态 2–4 路召回 + 冗余覆盖，消除延迟翻倍问题。四条可选通道分别是：
1. Dense 语义路：BGE (Qdrant text_768) —— 所有问题
2. 关键词精确路：BM25 (ES) —— 所有问题
3. 视觉语义路：CLIP (Qdrant image_512，受判别路由控制) —— 仅复杂且视觉相关
4. 改写泛化路：Query Rewrite 变体 Query 的 Dense 检索 —— 仅复杂问题

简单问题只跑 1+2 两路；复杂问题加第 4 路；复杂且视觉相关再加第 3 路。
在线主链路（core/pipeline.py）因此是动态 2–4 路。实际启用哪些通道由调用方本次传入的
top_k_per_path 决定：省略的通道即本次禁用，传 None 表示使用 config.json 的完整拓扑。
本管理器本身不保证路数下界——直接调用 execute() 可以传任意子集或空映射。

ES Fallback 是一次降级补召回，不是新的一路：它在 RRF 之后直接追加到 all_results，
不进入 path_results，因此既不参与融合也不计入路数。其触发条件**只有**融合后有效文档数
< FALLBACK_MIN_DOC_IDS 这一个；Qdrant 路径异常只记一条说明「哪一路降级了」的 warning，
不会独立触发 fallback，warning 里也不声称 fallback 已触发。

融合只有这一个入口：下面的 `rrf_fusion` 调用。查询感知权重由 `rrf_weights` 传入并在此
一次性消费；调用链下游（`core/pipeline.py` 的 `_union_dedup`）不再重算分数、不再重排。

路径名即 `path_results` 的 key，也是 `config.json` → `retrieval.parallel_paths` 的键、
`_build_rrf_weights()` 产出权重的 key。三处必须逐字一致，否则该路的权重会被静默忽略、
该路的失败诊断分支会永不可达。

权限过滤在 Python 层执行（Qdrant pre-filter 处理状态+版本过滤）。
RBAC 位掩码过滤在召回后通过 is_allowed() 二次校验，并在融合与 fallback 之后再兜底一次。
"""

from __future__ import annotations

import inspect
import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Any, NamedTuple

import numpy as np

from common.audit import log_audit_event
from common.config import get_config_dict
from core.pipeline_context import SessionState
from monitoring.otel_tracer import MetricsCollector
from retrieval.clip_path_status import ClipPathOutcome, ClipPathStatus
from retrieval_service.rerank.rrf_fusion import rrf_fusion

config = get_config_dict()

logger = logging.getLogger(__name__)


def _record_metrics(record, **kwargs) -> None:
    """Record into the shared collector, never letting telemetry affect recall.

    Uses the process-wide ``common.tracing.get_metrics()`` singleton rather than a local
    instance: a per-instance collector would split one counter across several series and
    make the totals meaningless to an operator.
    """
    try:
        from common.tracing import get_metrics

        record(get_metrics(), **kwargs)
    except Exception:
        logger.debug("CLIP 路径指标记录失败", exc_info=True)


#: Unique documents below this count after fusion trigger the ES fallback.
#: The only trigger for that supplementary recall; a failing Qdrant path is
#: reported but does not start it.
FALLBACK_MIN_DOC_IDS = 50


@dataclass(frozen=True)
class GraphPathOutcome:
    """What the graph retrieval path produced for **one** request.

    The typed payload and the flat recall projection travel together, but they
    are not the same thing: the flat list is ranked by the CrossEncoder, while
    the typed payload (facts, paths, rule verdicts) must survive ranking
    untouched. Keeping them in one value means the caller cannot accidentally
    mix one request's typed payload with another request's flat list.
    """

    #: Flat projection of the graph facts onto the recall contract.
    results: list = field(default_factory=list)
    #: The typed graph payload, or ``None`` when the path did not run.
    graph_result: Any | None = None


class ParallelRecallOutcome(NamedTuple):
    """The typed result of one :meth:`ParallelRecallManager.execute` call.

    Every field belongs to a single invocation. Nothing here is stored on the
    manager, because the manager is a process-wide singleton that serves
    concurrent requests: an instance attribute holding a business result would
    be readable by the next request, and by a concurrent one.
    """

    #: Fused recall results for this request.
    results: list
    #: Retrieval agreement score for this request.
    agreement_score: float
    #: Typed graph payload for this request, or ``None``.
    graph_result: Any | None = None


class ParallelRecallManager:
    """
    并行多路召回管理器

    并行执行本次请求 top_k_per_path 中启用（或在完整拓扑下默认启用）的通道，
    每路独立配置 top_k，输出 Union Recall Set，后续去冗归一化后进入 Rerank 层。
    在线主链路（core/pipeline.py）启用 2–4 路；本管理器不强制这个区间。
    """

    def __init__(self):
        self._dense_retriever = None
        self._bm25_retriever = None
        self._clip_retriever = None
        self._rewrite_variants_retriever = None
        self._graph_retriever = None
        self.max_workers = 4
        # CLIP 的同步召回共用一个长驻单线程池，而不是每请求新建。
        # 单槽闸门保证同一时刻至多一个 CLIP 任务在执行：CLIP 前向无法安全取消，
        # 因此超时的任务被「遗弃」而不是等待，队列也不会在慢模型下无限增长。
        self._clip_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="clip-recall")
        self._clip_slot = threading.Lock()
        self._clip_status = ClipPathStatus()
        self._clip_status_lock = threading.Lock()
        logger.info("ParallelRecallManager 初始化完成")

    @property
    def clip_embedding_service(self):
        """Manager-scoped CLIP encoder, created once.

        Previously ``_recall_clip`` constructed a fresh ``EmbeddingService`` per request.
        Because the CLIP weights load lazily, that turned every multimodal request into a
        full weight reload and put the load permanently outside the sync budget. Caching
        the service keeps the injection point (``models.embedding_service.EmbeddingService``
        is still imported at first use) while loading the weights once per process.
        """
        if getattr(self, "_clip_embedding_service", None) is None:
            from models.embedding_service import EmbeddingService

            self._clip_embedding_service = EmbeddingService()
        return self._clip_embedding_service

    def _ensure_clip_runtime(self) -> None:
        """Lazily create the CLIP execution runtime.

        ``__init__`` sets these, but the test suite (and any caller substituting the
        retrievers) legitimately builds the manager without it. Initialising on first
        use keeps the single-slot guarantee without requiring every construction path to
        remember it.
        """
        if not hasattr(self, "_clip_pool"):
            self._clip_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="clip-recall")
        if not hasattr(self, "_clip_slot"):
            self._clip_slot = threading.Lock()
        if not hasattr(self, "_clip_status_lock"):
            self._clip_status_lock = threading.Lock()
        if not hasattr(self, "_clip_status"):
            self._clip_status = ClipPathStatus()

    def clip_path_status(self) -> ClipPathStatus:
        """Terminal status of the most recent CLIP path attempt.

        Read by :meth:`execute` for degradation reporting and metrics. A ``UNSET``
        status means the path was substituted rather than executed, which is treated as
        "not instrumented" rather than as a failure.
        """
        self._ensure_clip_runtime()
        with self._clip_status_lock:
            return self._clip_status

    def _set_clip_path_status(self, status: ClipPathStatus) -> None:
        self._ensure_clip_runtime()
        with self._clip_status_lock:
            self._clip_status = status

    @staticmethod
    def _clip_status_callback_supported(recall_method) -> bool:
        """Keep injected legacy three-argument recall methods callable."""
        try:
            parameters = inspect.signature(recall_method).parameters
        except (TypeError, ValueError):
            return False
        return "on_status" in parameters or any(
            parameter.kind is inspect.Parameter.VAR_KEYWORD for parameter in parameters.values()
        )

    def warm_up_clip(self) -> tuple[bool, str]:
        """Load the shared query-side CLIP encoder before the first request.

        The encoder is shared across requests (``clip_embedding_service``), but its weights
        load lazily. Without an explicit warm-up the first multimodal request after every
        process start pays the load inside ``clip_sync.timeout_ms``, abandons the attempt
        and returns no visual hits — a self-healing but silently thinner first result. This
        runs the load (and one encode) at start-up instead.

        Returns ``(ok, detail)`` and never raises. On failure the caller keeps the process
        running: the state is reported through :meth:`clip_warmup_status` rather than
        surfaced as a per-request ``model_unavailable`` surprise.
        """
        self._ensure_clip_runtime()
        ok, detail = self.clip_embedding_service.warm_up_clip()
        with self._clip_status_lock:
            self._clip_warmup = {"state": "READY" if ok else "DEGRADED", "detail": detail}
        return ok, detail

    def clip_warmup_status(self) -> dict:
        """Start-up warm-up state of the CLIP query encoder.

        ``PENDING`` means warm-up has not been attempted; ``READY`` / ``DEGRADED`` are the
        outcomes of the last attempt. This is the health surface for the cold-start fix.
        """
        self._ensure_clip_runtime()
        state = getattr(self, "_clip_warmup", None)
        if state is None:
            return {"state": "PENDING", "detail": ""}
        return dict(state)

    @property
    def dense_retriever(self):
        if self._dense_retriever is None:
            from retrieval.dense_retriever import DenseRetriever

            self._dense_retriever = DenseRetriever()
        return self._dense_retriever

    @property
    def bm25_retriever(self):
        if self._bm25_retriever is None:
            from retrieval.bm25_retriever import BM25Retriever

            self._bm25_retriever = BM25Retriever()
        return self._bm25_retriever

    @property
    def clip_retriever(self):
        if self._clip_retriever is None:
            from retrieval.clip_retriever import CLIPRetriever

            self._clip_retriever = CLIPRetriever()
        return self._clip_retriever

    @property
    def graph_retriever(self):
        """The graph retrieval path.

        The retriever is created lazily and only when the graph capability is
        enabled, so a deployment with the graph switched off never opens a
        database connection.
        """
        if self._graph_retriever is None:
            from retrieval.graph_retriever import GraphRetriever

            graph_cfg = config.get("graph", {}) or {}
            if not graph_cfg.get("enabled", False):
                raise RuntimeError("the graph retrieval path is disabled")
            budget_cfg = graph_cfg.get("budget", {}) or {}
            from knowledge_graph.store import GraphBudget, build_store_from_config

            budget = GraphBudget(
                max_depth=int(budget_cfg.get("max_depth", 3)),
                max_results=int(budget_cfg.get("max_results", 200)),
                timeout_ms=int(budget_cfg.get("timeout_ms", 800)),
                max_candidates=int(budget_cfg.get("max_candidates", 50)),
            )
            store = build_store_from_config(config, mode="read")
            self._graph_retriever = GraphRetriever(store, budget=budget)
        return self._graph_retriever

    def _apply_rbac_filter(self, results: list, user_role_mask: int, user_dept_mask: int) -> list:
        """
        RBAC 后置过滤

        Qdrant pre-filter 无法处理位掩码运算，因此在 Python 层
        用 is_allowed() 对召回结果进行角色/部门权限过滤。
        """
        from common.auth import is_document_authorized

        filtered = []
        for r in results:
            metadata = getattr(r, "metadata", None)
            if is_document_authorized(metadata, user_role_mask, user_dept_mask):
                filtered.append(r)
        return filtered

    def execute(
        self,
        query: str,
        query_embedding: np.ndarray,
        user_role_mask: int,
        user_dept_mask: int,
        use_clip: bool = True,
        clip_top_k: int = 20,
        top_k_per_path: dict = None,
        rrf_weights: dict[str, float] | None = None,
        on_degradation: Callable[[tuple[str, ...]], None] | None = None,
    ) -> ParallelRecallOutcome:
        """
        并行执行多路召回

        Args:
            query: 改写后的查询文本
            query_embedding: BGE 查询向量 (768d)
            user_role_mask: 用户角色位掩码
            user_dept_mask: 用户部门位掩码
            use_clip: 是否启用 CLIP 视觉路
            clip_top_k: CLIP 同步召回 top_k
            top_k_per_path: 各路 top_k 配置
            rrf_weights: 本次查询的各路 RRF 权重（query-aware）。为 None 时回退到
                config.json 的静态 retrieval.rrf.weights。显式传入空 dict 表示
                「不做加权」，由 rrf_fusion 按等权重（1.0）处理。
            on_degradation: Optional request-scoped notification for execution failures.
                Empty results are not failures and do not invoke the callback.

        Returns:
            A :class:`ParallelRecallOutcome` whose three fields all belong to
            **this** invocation. The graph payload is ``None`` when the graph
            path did not run, was disabled, failed, or degraded.
        """
        from auth.bitmask_rbac import build_qdrant_filter, build_qdrant_image_filter
        from common.release_contract import (
            current_manifest,
            filter_release_candidates,
            graph_capability_enabled,
            industrial_enabled,
        )

        # None means "use the canonical full topology".  A caller-supplied
        # mapping is instead the topology for *this request*: omitted paths are
        # intentionally disabled (the online pipeline uses this to route simple
        # queries through BGE + BM25 only).
        if top_k_per_path is None:
            top_k_per_path = config["retrieval"]["parallel_paths"]

        active_epoch = config.get("knowledge_version_epoch", "default")
        if industrial_enabled():
            current_manifest(active_epoch)
        qdrant_filter = build_qdrant_filter(user_role_mask, user_dept_mask, active_epoch)
        image_qdrant_filter = build_qdrant_image_filter(user_role_mask, user_dept_mask, active_epoch)

        log_audit_event(
            event_type="recall_filter",
            request_id="",
            user_role_mask=user_role_mask,
            filter_expr=str(qdrant_filter),
        )

        all_results = []
        path_results: dict[str, list] = {}  # 各路径独立结果（用于计算 agreement）
        futures = {}
        clip_pre_filter_hits: dict[str, int] = {}
        failed_paths: set[str] = set()
        clip_statuses: list[ClipPathStatus] = []
        # Request-scoped: the typed graph payload produced by *this* call.
        # It is never stored on the manager, so a later or concurrent request
        # cannot read it.
        graph_result: Any | None = None

        def _capture_clip_status(status: ClipPathStatus) -> None:
            # Keep the terminal status local to this execute() call. The manager-wide
            # status remains useful for direct diagnostics, but another request may
            # overwrite it before this request reaches its degradation check.
            clip_statuses.append(status)

        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            # ① Dense 语义路 (BGE → Qdrant)
            dense_cfg = top_k_per_path.get("dense_bge")
            if dense_cfg is not None and dense_cfg.get("enabled", True):
                futures[
                    executor.submit(self._recall_dense, query_embedding, qdrant_filter, dense_cfg.get("top_k", 50))
                ] = "dense_bge"

            # ② BM25 关键词精确路 (ES)
            bm25_cfg = top_k_per_path.get("bm25_es")
            if bm25_cfg is not None and bm25_cfg.get("enabled", True):
                futures[
                    executor.submit(
                        self._recall_bm25,
                        query,
                        user_role_mask,
                        user_dept_mask,
                        bm25_cfg.get("top_k", 50),
                    )
                ] = "bm25_es"

            # ③ CLIP 视觉语义路
            clip_cfg = top_k_per_path.get("clip_visual")
            if use_clip and clip_cfg is not None and clip_cfg.get("enabled", True):
                clip_status_kwargs = (
                    {"on_status": _capture_clip_status}
                    if self._clip_status_callback_supported(self._recall_clip)
                    else {}
                )
                futures[
                    executor.submit(
                        self._recall_clip,
                        query,
                        image_qdrant_filter,
                        clip_top_k,
                        **clip_status_kwargs,
                    )
                ] = "clip_visual"

            # ④ 改写泛化路（Query Rewrite 变体）
            # 路径名与 config.json → retrieval.parallel_paths 的键一致，
            # 也与 _build_rrf_weights 产出的权重 key 一致。
            rewrite_cfg = top_k_per_path.get("rewrite_variants")
            if rewrite_cfg is not None and rewrite_cfg.get("enabled", True):
                futures[
                    executor.submit(
                        self._recall_rewrite_variants,
                        query,
                        query_embedding,
                        qdrant_filter,
                        rewrite_cfg.get("top_k", 30),
                    )
                ] = "rewrite_variants"

            # ⑤ 图谱检索路（按需启用）
            # 只有在本次请求被判定为实体/关系/多跳/法规影响类问题时才提交；
            # 普通文档问答不经过这一路。失败不触发 ES Fallback，也不阻断其它路。
            graph_cfg = top_k_per_path.get("graph_retrieval")
            if graph_cfg is not None and graph_cfg.get("enabled", False) and graph_capability_enabled(config):
                futures[
                    executor.submit(
                        self._recall_graph,
                        query,
                        user_role_mask,
                        user_dept_mask,
                        active_epoch,
                        graph_cfg.get("top_k", 50),
                    )
                ] = "graph_retrieval"

            # 收集结果（各路独立存储，用于 RRF 融合）
            for future in as_completed(futures):
                path_name = futures[future]
                try:
                    outcome = future.result()
                    if path_name == "graph_retrieval":
                        # The graph path returns a typed payload next to its flat
                        # projection. Only this request's payload is kept.
                        if not isinstance(outcome, GraphPathOutcome):
                            raise TypeError(
                                f"the graph retrieval path must return a GraphPathOutcome, got {type(outcome).__name__}"
                            )
                        results = outcome.results
                        graph_result = outcome.graph_result
                        if graph_result is not None and getattr(graph_result, "degraded", False):
                            failed_paths.add(path_name)
                    else:
                        results = outcome
                    if path_name == "clip_visual":
                        # 授权过滤前的命中数，用于区分「无命中」与「全部被权限过滤」。
                        clip_pre_filter_hits["clip_visual"] = len(results)
                    results = self._apply_rbac_filter(results, user_role_mask, user_dept_mask)
                    results = filter_release_candidates(results, active_epoch)
                    path_results[path_name] = results
                    all_results.extend(results)
                    logger.info(f"召回路 [{path_name}] 返回 {len(results)} 条结果")
                except Exception as e:
                    logger.error(f"召回路 [{path_name}] 失败: {e}")
                    failed_paths.add(path_name)

        # RRF 融合 — 替代简单拼接
        try:
            rrf_config = config["retrieval"]["rrf"]
            fused_results = rrf_fusion(
                path_results,
                k=rrf_config.get("k", 60),
                # `is not None` 而不是 `or`：rrf_fusion 的契约是「None 或空 dict 时
                # 等权重」，因此空 dict 是一个有意义的显式取值，不能被当成「未传入」
                # 而被静态 config 权重悄悄顶替。未传参的调用方仍走 config 回退。
                weights=(rrf_weights if rrf_weights is not None else rrf_config.get("weights", None)),
            )
            all_results = fused_results
            logger.info(
                f"RRF 融合完成: {sum(len(v) for v in path_results.values())} 输入 → {len(all_results)} 条融合结果"
            )
        except Exception as e:
            logger.warning(f"RRF 融合失败，回退到简单合并: {e}")
            failed_paths.add("rrf_fusion")

        # 计算 Retrieval Agreement Score（PRD §7.2）
        agreement_score = self._compute_agreement_score(path_results)

        # ES Fallback — degraded supplementary recall, not a fifth path. It is
        # appended to all_results after RRF and never enters path_results, so it
        # neither participates in fusion nor counts as a recall path. Only the
        # `len(all_doc_ids) < FALLBACK_MIN_DOC_IDS` condition below actually runs
        # it; a failing Qdrant path is reported separately and never triggers it.
        all_doc_ids = {r.doc_id for r in all_results}
        qdrant_paths = {"dense_bge", "clip_visual", "rewrite_variants"}
        # 结构性失败：路径未出现在 path_results 中（future 本身抛错）。
        failed_qdrant_paths = failed_paths.intersection(qdrant_paths)
        # CLIP 路径自带结构化状态，因此它的失败不依赖「整体召回是否偏少」这一旁证：
        # 即使其余通道返回了大量文档，一次视觉召回失败也必须被报告。
        # Never consult the manager-wide status here: another concurrent request
        # may have overwritten it. UNSET is neutral for an injected path that does
        # not report its per-execution status.
        clip_status = clip_statuses[-1] if clip_statuses else ClipPathStatus()
        if "clip_visual" in path_results and clip_status.is_failure:
            failed_paths.add("clip_visual")
            failed_qdrant_paths.add("clip_visual")
            logger.warning(
                "CLIP 视觉召回降级: outcome=%s detail=%s elapsed=%.0fms",
                clip_status.outcome.value,
                clip_status.detail or "-",
                clip_status.elapsed_ms,
            )
        elif (
            "clip_visual" in path_results
            and clip_status.outcome is ClipPathOutcome.EMPTY
            and clip_pre_filter_hits.get("clip_visual", 0) > 0
            and not path_results["clip_visual"]
        ):
            # 有命中但授权过滤后为空：这是权限结果，不是召回失败，单独计数。
            self._record_clip_authorization_filtered(clip_pre_filter_hits["clip_visual"])
        empty_qdrant_paths: set[str] = set()
        if len(all_doc_ids) < 10:
            empty_qdrant_paths = {
                path_name for path_name in qdrant_paths if path_name in path_results and not path_results[path_name]
            }
        if failed_qdrant_paths:
            # Reports which Qdrant-backed path degraded, and nothing about the
            # fallback: the fallback runs only under the `len(all_doc_ids) < 50`
            # condition below, and it may not run at all. Claiming here that it
            # was triggered would send an operator looking for a fallback log
            # line that was never written.
            logger.warning(
                f"Qdrant 路径异常，召回覆盖降级: {sorted(failed_qdrant_paths)}"
                f"（ES Fallback 是否运行，由融合后有效文档数 <{FALLBACK_MIN_DOC_IDS} 单独决定）"
            )
        elif empty_qdrant_paths:
            logger.info("Qdrant 路径无有效结果（可能无命中或被权限/版本过滤）: %s", sorted(empty_qdrant_paths))
        if len(all_doc_ids) < FALLBACK_MIN_DOC_IDS:
            logger.info(f"召回有效文档数 {len(all_doc_ids)} < {FALLBACK_MIN_DOC_IDS}，触发 ES Fallback")
            try:
                fallback_results = self._recall_es_fallback(query, user_role_mask, user_dept_mask, top_k_per_path)
                fallback_results = filter_release_candidates(fallback_results, active_epoch)
                if fallback_results:
                    all_results.extend(fallback_results)
                    logger.info(f"ES Fallback 补充召回 {len(fallback_results)} 条")
            except Exception as e:
                logger.warning(f"ES Fallback 失败: {e}")
                failed_paths.add("bm25_fallback")

        if failed_paths and on_degradation is not None:
            on_degradation(tuple(sorted(failed_paths)))

        # Keep the authorization boundary after fallback and fusion as a final
        # guard against a retrieval channel returning an unfiltered candidate.
        fused = self._apply_rbac_filter(all_results, user_role_mask, user_dept_mask)
        return ParallelRecallOutcome(
            results=fused,
            agreement_score=agreement_score,
            graph_result=graph_result,
        )

    def _recall_dense(self, query_embedding, qdrant_filter, top_k) -> list:
        """Dense 语义召回"""
        from core.pipeline_context import RecallResult

        hits = self.dense_retriever.search(query_embedding, qdrant_filter, top_k)
        return [
            RecallResult(
                doc_id=h["doc_id"],
                content=h["content"],
                score=h["score"],
                source="dense_bge",
                metadata=h.get("metadata", {}),
            )
            for h in hits
        ]

    def _recall_bm25(self, query, user_role_mask, user_dept_mask, top_k) -> list:
        """BM25 关键词召回"""
        from core.pipeline_context import RecallResult

        hits = self.bm25_retriever.search(query, user_role_mask, user_dept_mask, top_k)
        return [
            RecallResult(
                doc_id=h["doc_id"],
                content=h["content"],
                score=h["score"],
                source="bm25_es",
                metadata=h.get("metadata", {}),
            )
            for h in hits
        ]

    def _recall_clip(
        self,
        query,
        qdrant_filter,
        top_k,
        *,
        on_status: Callable[[ClipPathStatus], None] | None = None,
    ) -> list:
        """CLIP 视觉语义召回（含 PRD §4.5 预算保护）。

        返回值契约不变：``list[RecallResult]``，异常时返回 ``[]``，因此 RRF、RBAC 与
        Evidence Gate 的下游语义完全不受影响。

        结构化状态通过 :meth:`clip_path_status` 旁路暴露，而不是改变返回类型——
        正常零命中与执行失败都表现为 ``[]``，但两者不再不可区分。

        ``on_status`` receives this invocation's terminal outcome so concurrent
        ``execute()`` calls do not infer request state from the shared last-status
        diagnostic.

        延迟契约：``clip_sync.timeout_ms`` 现在真正约束调用方等待时间。
        任务提交到长驻单线程池，超时后不等待（CLIP 前向无法安全取消），
        闸门保证至多一个任务在执行，后续请求快速失败而不是排在一个慢加载后面。
        """
        from concurrent.futures import TimeoutError as FuturesTimeout

        from core.pipeline_context import RecallResult

        clip_timeout_s = config.get("clip_sync", {}).get("timeout_ms", 120) / 1000.0
        started = time.perf_counter()
        self._ensure_clip_runtime()

        def _to_results(hits):
            return [
                RecallResult(
                    doc_id=h["doc_id"],
                    content=h.get("content", ""),
                    score=h["score"],
                    source="clip_visual",
                    metadata={
                        "image_uri": h.get("image_uri", ""),
                        **(h.get("metadata") or {}),
                    },
                )
                for h in hits
            ]

        def _finish(status: ClipPathStatus):
            status = ClipPathStatus(
                outcome=status.outcome,
                hit_count=status.hit_count,
                elapsed_ms=round((time.perf_counter() - started) * 1000, 3),
                detail=status.detail,
            )
            self._set_clip_path_status(status)
            if on_status is not None:
                on_status(status)
            self._record_clip_path_status(status)
            return status

        # 单槽闸门：上一次 CLIP 任务仍在执行时直接快速失败，而不是排队。
        if not self._clip_slot.acquire(blocking=False):
            logger.warning("CLIP 检索忙（上一任务仍在执行），跳过本次视觉召回")
            _finish(ClipPathStatus(ClipPathOutcome.BUSY))
            return []

        # 复用 manager 级缓存的 EmbeddingService。此前每请求新建一个服务，懒加载因此变成
        # 每请求重新读取 CLIP 权重，永远无法落在同步预算内。
        embedding_svc = self.clip_embedding_service

        def _do_clip():
            clip_embedding = embedding_svc.encode_text_clip(query)
            return self.clip_retriever.search(clip_embedding, qdrant_filter, top_k)

        future = self._clip_pool.submit(_do_clip)

        def _release(_fut=None):
            self._clip_slot.release()

        try:
            hits = future.result(timeout=clip_timeout_s)
        except (FuturesTimeout, TimeoutError) as exc:
            logger.warning("CLIP 检索超时 (%.0fms)，丢弃 CLIP 分支: %s", clip_timeout_s * 1000, type(exc).__name__)
            # 不 join：不阻塞调用方等待已超时的推理。闸门由回调在任务真正结束后释放。
            future.add_done_callback(_release)
            _finish(ClipPathStatus(ClipPathOutcome.TIMEOUT))
            return []
        except Exception as exc:
            _release()
            outcome, detail = self._classify_clip_failure(exc)
            logger.error("CLIP 视觉语义召回失败 [%s/%s]: %s", outcome.value, detail, type(exc).__name__)
            _finish(ClipPathStatus(outcome, detail=detail))
            return []

        _release()
        results = _to_results(hits)
        outcome = ClipPathOutcome.OK if results else ClipPathOutcome.EMPTY
        _finish(ClipPathStatus(outcome, hit_count=len(results)))
        return results

    @staticmethod
    def _record_clip_authorization_filtered(pre_filter_count: int) -> None:
        """Record that the visual path matched documents this caller may not see.

        This is an authorization outcome, not a recall failure: the path worked and the
        results were correctly removed. It is counted separately so an operator reading
        ``clip.path.degraded`` does not mistake a permission boundary for an outage.
        Only the count is recorded — never the document ids.
        """
        _record_metrics(MetricsCollector.record_clip_authorization_filtered, hidden_count=pre_filter_count)

    @staticmethod
    def _classify_clip_failure(exc: BaseException) -> tuple[ClipPathOutcome, str]:
        """把异常映射到封闭的失败分类集合。

        只使用异常类型与固定 token，绝不把查询文本、文档 ID 或异常消息放进分类，
        因为这些值会进入日志与指标名。无法识别的异常归入 ``UNKNOWN``，而不是伪装成
        一次健康的零命中。
        """
        import numpy as _np

        try:
            from qdrant_client.http.exceptions import UnexpectedResponse as _UnexpectedResponse
        except Exception:  # pragma: no cover - older/newer clients
            _UnexpectedResponse = ()

        if isinstance(exc, ImportError | ModuleNotFoundError):
            return ClipPathOutcome.MODEL_UNAVAILABLE, "not_installed"
        if isinstance(exc, FileNotFoundError):
            return ClipPathOutcome.MODEL_UNAVAILABLE, "missing_weights"
        if isinstance(exc, OSError):
            return ClipPathOutcome.MODEL_UNAVAILABLE, "missing_weights"
        if isinstance(exc, ValueError) and ("vector" in str(exc).lower() or "shape" in str(exc).lower()):
            return ClipPathOutcome.DIMENSION_MISMATCH, "query_vs_collection"
        if _UnexpectedResponse and isinstance(exc, _UnexpectedResponse):
            return ClipPathOutcome.QDRANT_FAILED, "qdrant_error"
        if isinstance(exc, _np.linalg.LinAlgError):
            return ClipPathOutcome.ENCODE_FAILED, "encoder_error"
        if isinstance(exc, RuntimeError) and "clip" in str(exc).lower():
            return ClipPathOutcome.MODEL_UNAVAILABLE, "loader_error"
        if isinstance(exc, ValueError):
            return ClipPathOutcome.DIMENSION_MISMATCH, "query_vs_collection"
        return ClipPathOutcome.UNKNOWN, "unclassified"

    @staticmethod
    def _record_clip_path_status(status: ClipPathStatus) -> None:
        """Emit the CLIP path outcome into the existing tracer.

        Reuses ``MetricsCollector.record_clip_path_attempt`` from
        ``monitoring/otel_tracer``; no parallel monitoring stack is introduced.
        """
        _record_metrics(
            MetricsCollector.record_clip_path_attempt,
            outcome=status.outcome.value,
            detail=status.detail,
            elapsed_ms=status.elapsed_ms,
        )

    def _recall_graph(
        self,
        query: str,
        user_role_mask: int,
        user_dept_mask: int,
        epoch: str,
        top_k: int,
    ) -> GraphPathOutcome:
        """Retrieve typed graph facts and project them onto the recall contract.

        The projection is deliberately thin: a graph fact becomes one
        ``RecallResult`` whose ``doc_id`` is the evidence chunk it points at,
        so the existing fusion, RBAC and gate machinery treats it exactly like
        any other recall path. The *typed* payload — the paths, the rule
        verdicts, the completeness declaration — is returned beside the flat
        list and is published on the request context by the pipeline.

        The typed payload is **returned**, never stored on the manager. The
        manager is a process-wide singleton, so an instance attribute would let
        one request's graph facts be read by the next request — a permission
        leak, not a race.
        """
        from core.pipeline_context import RecallResult
        from retrieval.graph_retriever import GraphRequest

        retriever = self.graph_retriever
        result = retriever.retrieve(
            GraphRequest(
                query=query,
                user_role_mask=user_role_mask,
                user_dept_mask=user_dept_mask,
                epoch=epoch,
                max_results=top_k,
            )
        )

        results: list = []
        seen: set[str] = set()
        for fact in result.facts:
            chunk_ids = fact.evidence_chunk_ids or ()
            for chunk_id in chunk_ids:
                if chunk_id in seen:
                    continue
                seen.add(chunk_id)
                results.append(
                    RecallResult(
                        doc_id=chunk_id,
                        content=self._graph_content(fact),
                        score=float(fact.confidence) if fact.confidence else 0.0,
                        source="graph_retrieval",
                        metadata={
                            "graph_fact_id": fact.fact_id,
                            "graph_predicate": fact.predicate,
                            "graph_path": list(fact.path),
                            "graph_hop_count": fact.hop_count,
                            "graph_completeness": result.completeness,
                            "role_mask": fact.role_mask,
                            "dept_mask": fact.dept_mask,
                        },
                    )
                )
        return GraphPathOutcome(results=results, graph_result=result)

    @staticmethod
    def _graph_content(fact) -> str:
        """Render one graph fact as the text a reranker can read."""
        parts = [f"{fact.subject_label} —{fact.predicate}→ {fact.object_label}"]
        if fact.path:
            parts.append(f"路径: {' → '.join(fact.path)}")
        if fact.evidence_chunk_ids:
            parts.append(f"证据块: {', '.join(fact.evidence_chunk_ids)}")
        return "；".join(parts)

    def _recall_rewrite_variants(self, query, query_embedding, qdrant_filter, top_k) -> list:
        """改写泛化路召回"""
        from core.pipeline_context import RecallResult
        from rewrite.query_rewriter import QueryRewriter

        rewriter = QueryRewriter()
        variants = rewriter.generate_variants(query)

        results = []
        for variant in variants[:3]:
            variant_embedding = self.dense_retriever.encode(variant)
            hits = self.dense_retriever.search(variant_embedding, qdrant_filter, top_k // 3)
            results.extend(
                [
                    RecallResult(
                        doc_id=h["doc_id"],
                        content=h["content"],
                        score=h["score"],
                        source="rewrite_variants",
                        metadata={"variant_query": variant, **(h.get("metadata") or {})},
                    )
                    for h in hits
                ]
            )
        return results

    def _recall_es_fallback(self, query, user_role_mask, user_dept_mask, top_k_per_path) -> list:
        """
        ES Fallback 召回（PRD §7.1）

        当 Qdrant 不可用或召回有效文档数 < 50 时，自动切换到 ES 全文检索。
        """
        from core.pipeline_context import RecallResult

        fallback_top_k = top_k_per_path.get("bm25_es", {}).get("top_k", 50)
        hits = self.bm25_retriever.fallback_search(
            query,
            user_role_mask=user_role_mask,
            user_dept_mask=user_dept_mask,
            top_k=fallback_top_k,
        )
        return [
            RecallResult(
                doc_id=h["doc_id"],
                content=h["content"],
                score=h["score"],
                source="bm25_fallback",
                metadata=h.get("metadata", {}),
            )
            for h in hits
        ]

    def _compute_agreement_score(self, path_results: dict[str, list]) -> float:
        """
        检索一致性评分（PRD §7.2）

        衡量多路召回结果的语义簇一致性：
        1. 主评分：MiniBatchKMeans 聚类 + 簇内熵值（使用 score + hash 代理向量）
        2. 辅评分：各路径 Top-K 文档集合的 Jaccard 相似度均值
        低一致性时 Evidence Gate 应提高阈值（保守策略）。
        """
        all_doc_ids = []
        doc_embeddings = []
        source_topks: dict[str, set[str]] = {}

        for path_name, results in path_results.items():
            doc_ids = set()
            for r in results[:10]:
                doc_ids.add(r.doc_id)
                if r.doc_id not in all_doc_ids:
                    all_doc_ids.append(r.doc_id)
                    # 使用 score + hash 作为代理向量
                    doc_embeddings.append([r.score, hash(r.doc_id) % 1000 / 1000.0])
            source_topks[path_name] = doc_ids

        # ① MiniBatchKMeans 聚类一致性（PRD §7.2 核心要求）
        clustering_score = 0.5  # 默认中性
        if len(doc_embeddings) >= 4:
            try:
                import numpy as np
                from sklearn.cluster import MiniBatchKMeans

                X = np.array(doc_embeddings, dtype=np.float32)
                n_clusters = min(3, len(X) // 2)
                if n_clusters >= 2:
                    km = MiniBatchKMeans(n_clusters=n_clusters, random_state=42, n_init=3)
                    labels = km.fit_predict(X)

                    from collections import Counter

                    total = len(labels)
                    label_counts = Counter(labels)
                    entropy = 0.0
                    for count in label_counts.values():
                        p = count / total
                        if p > 0:
                            entropy -= p * __import__("math").log2(p)
                    max_entropy = __import__("math").log2(n_clusters) if n_clusters > 1 else 1.0
                    clustering_score = 1.0 - (entropy / max_entropy) if max_entropy > 0 else 0.5
                    logger.debug(f"KMeans 聚类一致性: entropy={entropy:.3f}, score={clustering_score:.3f}")
            except Exception as e:
                logger.debug(f"KMeans 聚类评分降级为 Jaccard: {e}")

        # ② Jaccard 相似度均值（辅助评分）
        sources = list(source_topks.values())
        jaccard_score = 0.0
        if len(sources) >= 2:
            agreements = []
            for i in range(len(sources)):
                for j in range(i + 1, len(sources)):
                    intersection = len(sources[i] & sources[j])
                    union = len(sources[i] | sources[j])
                    if union > 0:
                        agreements.append(intersection / union)
            jaccard_score = sum(agreements) / len(agreements) if agreements else 0.0

        # 综合评分：聚类一致性 70% + Jaccard 30%
        return clustering_score * 0.7 + jaccard_score * 0.3

    def recall_async_clip(
        self,
        query: str,
        qdrant_filter,
        session: SessionState = None,
        top_k: int = None,
        user_role_mask: int = 0,
        user_dept_mask: int = 0,
    ) -> list:
        """
        CLIP 异步补召回（PRD §6 异步机制）

        后台 TopK=100 异步执行，结果存入 SessionState.async_clip_results。
        多轮对话时预热复用异步结果。

        Args:
            query: 查询文本
            qdrant_filter: Qdrant Filter 对象
            session: 会话状态（用于存储/复用异步结果）
            top_k: 召回数量（默认从配置读取）
        """
        from core.pipeline_context import RecallResult

        clip_cfg = config.get("clip_async", {})
        if not clip_cfg.get("enabled", False):
            return []

        # 多轮预热：检查 session 中是否有可复用的异步结果
        if session and clip_cfg.get("preheat_on_multiturn", False):
            cached = session.async_clip_results
            if cached:
                logger.info(f"CLIP 异步预热命中: {len(cached)} 条")
                return self._apply_rbac_filter(cached, user_role_mask, user_dept_mask)

        top_k = top_k or clip_cfg.get("top_k", 100)

        try:
            from auth.bitmask_rbac import build_qdrant_image_filter

            # Reuse the manager-scoped, warm-up-loaded encoder. Constructing a fresh
            # EmbeddingService here (as the sync path did before #99) reloads the CLIP
            # weights on every async call, which both exceeds the 0.5s background budget
            # the caller allows and holds a second copy of the model in memory.
            embedding_svc = self.clip_embedding_service
            clip_embedding = embedding_svc.encode_text_clip(query)
            if qdrant_filter is None:
                active_epoch = config.get("knowledge_version_epoch", "default")
                qdrant_filter = build_qdrant_image_filter(user_role_mask, user_dept_mask, active_epoch)
            hits = self.clip_retriever.search(clip_embedding, qdrant_filter, top_k)

            results = [
                RecallResult(
                    doc_id=h["doc_id"],
                    content=h.get("content", ""),
                    score=h["score"],
                    source="clip_async",
                    metadata={
                        "image_uri": h.get("image_uri", ""),
                        **(h.get("metadata") or {}),
                    },
                )
                for h in hits
            ]

            # 存入 session 供后续轮次复用
            if session:
                session.store_async_clip_result(results)

            return self._apply_rbac_filter(results, user_role_mask, user_dept_mask)

        except Exception as e:
            logger.warning(f"CLIP 异步补召回失败: {e}")
            return []
