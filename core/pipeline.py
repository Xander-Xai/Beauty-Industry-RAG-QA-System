"""
在线 RAG 管线编排器（核心中枢）

对应 readme 4.1 节核心链路：
Query → 用户身份解析 → 复杂度评估 + Query Rewrite → 权限绑定的二级缓存（L1/L2）
  MISS: 双 Embedding 路由
  → 并行多路召回 → Union 合并去冗 → BiEncoder 宽保留 → Rerank Batch Aggregator
  → CrossEncoder Ensemble → Evidence Ensemble Gate → LLM 生成 → Answer Gate
"""

from __future__ import annotations

import concurrent.futures
import contextlib
import hashlib
import json
import logging
import time

from common.audit import log_audit_event
from common.config import get_config_dict
from common.release_contract import filter_release_candidates, graph_capability_enabled, industrial_enabled
from core.exceptions import InfrastructureError
from retrieval.injection_scan import DOWNWEIGHT, FLAG, QUARANTINE, REFUSE

config = get_config_dict()

logger = logging.getLogger(__name__)

#: 用户可见的"无可用证据"拒答话术。三处拒答分支共用同一个常量：evidence gate 拒答、
#: answer gate NLI 矛盾拒答、注入扫描拒答。
EVIDENCE_REFUSAL_RESPONSE = "无法确认相关信息，请补充更多细节或换个方式提问。"

#: 注入扫描判定为整请求拒答时使用的用户可见话术。刻意复用同一个拒答文案，
#: 不向调用方回送检测信号。
INJECTION_REFUSAL_RESPONSE = EVIDENCE_REFUSAL_RESPONSE


class OnlineRAGPipeline:
    """
    在线 RAG 推理管线

    编排顺序（对应 readme 4.1）：
    1. 身份解析与权限绑定
    2. 复杂度评估（BERT 二分类）+ Query Rewrite（路由增强器）
    3. 按 rewritten_query / requires_context / owner_id 决定缓存隔离
    4. KV 准入控制
    6. 双 Embedding 路由 + CLIP 判别
    7. 并行多路召回（Dense/BM25/CLIP/Rewrite变体）
    8. Union 合并去冗
    9. BiEncoder 宽保留（Top150）
    10. CrossEncoder Ensemble + GPU 批处理
    11. Evidence Ensemble Gate（投票机制）
    12. LLM 生成（按复杂度路由 4B/14B）
    13. Answer Gate（NLI 校验）
    """

    def __init__(self):
        """懒加载各子模块，避免启动时全部加载模型"""
        self._router = None
        self._cache = None
        self._admission = None
        self._complexity_evaluator = None
        self._query_rewriter = None
        self._embedding_service = None
        self._parallel_recall = None
        self._bi_encoder = None
        self._cross_encoder_ensemble = None
        self._evidence_gate = None
        self._llm_client = None
        self._answer_gate = None
        self._otel_tracer = None
        self._ab_platform = None  # A/B 实验平台
        self._blip_service = None  # BLIP 在线按需推理
        self._blip_detector = None  # BLIP 触发决策器
        # M-5: 共享线程池，避免每请求创建 ThreadPoolExecutor
        self._rewrite_pool = concurrent.futures.ThreadPoolExecutor(max_workers=2)
        self._clip_pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        logger.info("OnlineRAGPipeline 初始化完成（子模块懒加载）")

    # ─── 懒加载属性 ────────────────────────────────────────

    @property
    def router(self):
        if self._router is None:
            from router.stateless_router import StatelessRouter

            self._router = StatelessRouter()
        return self._router

    @property
    def cache(self):
        if self._cache is None:
            from cache.redis_cache import RedisCache

            self._cache = RedisCache()
        return self._cache

    @property
    def admission(self):
        if self._admission is None:
            from admission.kv_admission import KVAdmissionControl

            self._admission = KVAdmissionControl()
        return self._admission

    @property
    def complexity_evaluator(self):
        if self._complexity_evaluator is None:
            from models.complexity_evaluator import ComplexityEvaluator

            self._complexity_evaluator = ComplexityEvaluator()
        return self._complexity_evaluator

    @property
    def query_rewriter(self):
        if self._query_rewriter is None:
            from rewrite.query_rewriter import QueryRewriter

            self._query_rewriter = QueryRewriter()
        return self._query_rewriter

    @property
    def embedding_service(self):
        if self._embedding_service is None:
            from models.embedding_service import EmbeddingService

            self._embedding_service = EmbeddingService()
        return self._embedding_service

    @property
    def parallel_recall(self):
        if self._parallel_recall is None:
            from retrieval.parallel_recall import ParallelRecallManager

            self._parallel_recall = ParallelRecallManager()
        return self._parallel_recall

    @property
    def bi_encoder(self):
        if self._bi_encoder is None:
            from retrieval.bi_encoder import BiEncoderReranker

            self._bi_encoder = BiEncoderReranker(embedding_service=self.embedding_service)
        return self._bi_encoder

    @property
    def cross_encoder_ensemble(self):
        if self._cross_encoder_ensemble is None:
            from retrieval.cross_encoder_ensemble import CrossEncoderEnsemble

            self._cross_encoder_ensemble = CrossEncoderEnsemble()
        return self._cross_encoder_ensemble

    @property
    def evidence_gate(self):
        if self._evidence_gate is None:
            from retrieval.evidence_gate import EvidenceEnsembleGate

            self._evidence_gate = EvidenceEnsembleGate()
        return self._evidence_gate

    @property
    def llm_client(self):
        if self._llm_client is None:
            from models.llm_client import LLMClient

            self._llm_client = LLMClient()
        return self._llm_client

    @property
    def answer_gate(self):
        if self._answer_gate is None:
            from retrieval.answer_gate import AnswerGate

            self._answer_gate = AnswerGate()
        return self._answer_gate

    @property
    def ab_platform(self):
        if self._ab_platform is None:
            from common.ab_testing import ABExperimentPlatform

            self._ab_platform = ABExperimentPlatform()
        return self._ab_platform

    @property
    def blip_service(self):
        if self._blip_service is None:
            from models.blip_service import BLIPInferenceService

            self._blip_service = BLIPInferenceService()
        return self._blip_service

    @property
    def otel_tracer(self):
        if self._otel_tracer is None:
            try:
                from monitoring.otel_tracer import OpenTelemetryTracer

                self._otel_tracer = OpenTelemetryTracer()
            except Exception:
                self._otel_tracer = "unavailable"
        return None if self._otel_tracer == "unavailable" else self._otel_tracer

    @property
    def blip_detector(self):
        if self._blip_detector is None:
            from models.blip_service import BLIPTargetDetector

            self._blip_detector = BLIPTargetDetector()
        return self._blip_detector

    # ─── 主处理入口 ────────────────────────────────────────

    def process(self, ctx) -> str:
        """
        在线推理主流程

        Args:
            ctx: RequestContext 实例

        Returns:
            最终回答文本
        """
        from core.pipeline_context import SessionState

        # PRD §12: OpenTelemetry 全链路追踪
        tracer = self.otel_tracer
        trace_ctx = tracer.trace("pipeline.process", {"request_id": ctx.request_id}) if tracer else None
        if trace_ctx:
            trace_ctx.__enter__()
        try:
            # 审计日志：记录查询接收事件（query 仅存哈希）
            log_audit_event(
                event_type="query_received",
                request_id=ctx.request_id,
                user_id=ctx.user_id,
                user_role_mask=ctx.user_role_mask,
                query=ctx.user_input,
                business_type=ctx.rewrite_result.business_type if ctx.rewrite_result else "",
            )

            t_total = time.time()
            try:
                # ① 身份解析（外部传入 ctx.user_role_mask / ctx.user_dept_mask）

                # ①-b A/B 实验分流（PRD §12.2）
                ab_overrides = {}
                try:
                    running_exps = [] if industrial_enabled() else self.ab_platform.get_running_experiments()
                    for exp in running_exps:
                        variant = self.ab_platform.assign_variant(ctx.user_id, exp.experiment_id)
                        if variant:
                            overrides = self.ab_platform.get_variant_config(ctx.user_id, exp.experiment_id)
                            if overrides:
                                ab_overrides.update(overrides)
                                ctx.ab_experiment = exp.experiment_id
                                ctx.ab_variant = variant.name
                                logger.debug(f"A/B 分流: exp={exp.experiment_id}, variant={variant.name}")
                except Exception as e:
                    logger.debug(f"A/B 实验分流跳过: {e}")

                # ② Cache reuse must wait until Rewrite has decided whether
                # this question depends on conversation memory. Looking up a
                # global raw-query key before that decision risks cross-session
                # and cross-user answer reuse.
                # ③+④ 并行执行 Query Rewrite + 复杂度评估（两者无数据依赖）
                t_rewrite = time.time()
                session_state = SessionState.for_identity(
                    ctx.session_id,
                    ctx.user_id,
                    ctx.user_role_mask,
                    ctx.user_dept_mask,
                    config.get("knowledge_version_epoch", "default"),
                )
                recent_dialogs = session_state.get_recent_queries()

                # M-5: 使用共享线程池，避免每请求创建 ThreadPoolExecutor
                pool = self._rewrite_pool

                # ③ Query Rewrite（路由增强器，失败降级不返回 503）
                def _do_rewrite():
                    try:
                        with tracer.trace("rewrite") if tracer else contextlib.nullcontext():
                            return self.query_rewriter.rewrite(ctx.user_input, recent_dialogs=recent_dialogs)
                    except Exception as e:
                        logger.warning(f"Query Rewrite 失败，降级为规则兜底: {e}")
                        return self._fallback_rewrite(ctx.user_input)

                # ④ 复杂度评估（提前至 model routing 之前）
                def _do_complexity():
                    try:
                        with tracer.trace("complexity_eval") if tracer else contextlib.nullcontext():
                            return self.complexity_evaluator.evaluate(ctx.user_input), None
                    except Exception as e:
                        logger.warning(f"复杂度评估失败，降级为简单模型: {e}")
                        return False, str(e)

                f_rewrite = pool.submit(_do_rewrite)
                f_complexity = pool.submit(_do_complexity)

                ctx.rewrite_result = f_rewrite.result()
                is_complex, complexity_err = f_complexity.result()
                if complexity_err:
                    ctx.degraded = True
                    ctx.fallback_reason = f"complexity_eval_fallback: {complexity_err}"

                elapsed_rewrite = (time.time() - t_rewrite) * 1000
                ctx.record_timing("rewrite", elapsed_rewrite)
                ctx.record_timing("complexity_eval", 0)  # 已并入 rewrite 计时

                # ⑤ 确定输出长度与模型路由
                business_type = ctx.rewrite_result.business_type
                # 从 model_routing 确定端点名，再取对应模型的 max_output_tokens
                from common.config import resolve_model_endpoint

                target_tier = "complex" if is_complex else "simple"
                target_endpoint = resolve_model_endpoint(target_tier)
                # 在 gpu0/gpu1 配置中查找对应端点的 max_output_tokens
                _max_tokens_cfg = (
                    config.get("gpu0", {}).get("models", {}).get(target_endpoint, {}).get("max_output_tokens")
                )
                if _max_tokens_cfg is None:
                    _max_tokens_cfg = (
                        config.get("gpu1", {}).get("models", {}).get(target_endpoint, {}).get("max_output_tokens", {})
                    )
                ctx.max_output_tokens = _max_tokens_cfg.get(business_type, 512)

                # PRD §4.4 保守执行策略：Rewrite 降级时强制提升检索量、禁用缓存、收缩输出
                is_fallback = ctx.rewrite_result.fallback
                if is_fallback:
                    ctx.max_output_tokens = max(ctx.max_output_tokens // 2, 256)  # 输出长度收缩
                    ctx.cache_hit_level = "DISABLED"  # 禁用缓存命中
                    logger.info("Rewrite 降级模式：TopK→300, 缓存禁用, 输出收缩")

                # ⑤-b Lookup uses rewritten query + the final requires_context
                # decision; user- and session-scoped when dialogue-dependent.
                if not is_fallback and self._read_cache_after_rewrite(ctx):
                    return ctx.final_response

                # ⑥ KV 准入控制（在 rewrite 之后以获取正确的 business_type 用于 P0/P1/P2 优先级）
                t_admit = time.time()
                with tracer.trace("admission") if tracer else contextlib.nullcontext():
                    admitted, admission_reason, admission_priority = self._check_admission(ctx)
                ctx.record_timing("admission_check", (time.time() - t_admit) * 1000)
                if not admitted:
                    ctx.final_response = self._handle_rejection(ctx, admission_reason)
                    return ctx.final_response

                # ⑦ 双 Embedding 路由 + CLIP 三档判别（PRD §4.5）
                t_embedding = time.time()
                with tracer.trace("embedding_route") if tracer else contextlib.nullcontext():
                    query_embedding = self.embedding_service.encode_text(ctx.rewrite_result.rewritten_query)
                    clip_use, clip_top_k = self._should_use_clip_sync(ctx.rewrite_result)
                    ctx.clip_use = clip_use
                    ctx.clip_top_k = clip_top_k
                ctx.record_timing("embedding_route", (time.time() - t_embedding) * 1000)

                # ⑧ 并行多路召回（PRD §7.1）
                # PRD §4.3: 简单 query（60-70%）仅走 BGE+BM25 两路；复杂 query 走完整四路
                t_recall = time.time()
                recall_outcome = None
                with tracer.trace("parallel_recall") if tracer else contextlib.nullcontext():
                    recall_top_k = dict(config["retrieval"]["parallel_paths"])
                    if not is_complex:
                        recall_top_k = {k: v for k, v in recall_top_k.items() if k in ("dense_bge", "bm25_es")}
                        logger.info("简单 query 路由: 仅 BGE+BM25 两路召回")
                    # PRD §4.4 保守执行：降级时 TopK 100→300
                    if is_fallback:
                        for path_key in recall_top_k:
                            recall_top_k[path_key] = {**recall_top_k[path_key], "top_k": 300}
                    if clip_use and "clip_visual" in recall_top_k:
                        recall_top_k["clip_visual"] = {**recall_top_k["clip_visual"], "top_k": clip_top_k}

                    # 图谱检索路：只在本次问题确实被判定为实体/关系/多跳/法规影响
                    # 类问题时启用；普通文档问答保持原有路径不变。
                    graph_decision = self._decide_graph_path(ctx)
                    if graph_decision is not None and "graph_retrieval" in recall_top_k:
                        recall_top_k["graph_retrieval"] = {
                            **recall_top_k["graph_retrieval"],
                            "enabled": True,
                        }
                        ctx.graph_query_type = graph_decision.query_type.value

                    rrf_weights = self._build_rrf_weights(
                        business_type=business_type,
                        is_visual_relevant=clip_use and clip_top_k > 20,
                    )

                    def _mark_recall_degraded(failed_paths: tuple[str, ...]) -> None:
                        ctx.degraded = True
                        reason = f"recall_paths_failed:{','.join(failed_paths)}"
                        if ctx.fallback_reason:
                            ctx.fallback_reason = f"{ctx.fallback_reason};{reason}"
                        else:
                            ctx.fallback_reason = reason

                    recall_outcome = self.parallel_recall.execute(
                        query=ctx.rewrite_result.rewritten_query,
                        query_embedding=query_embedding,
                        user_role_mask=ctx.user_role_mask,
                        user_dept_mask=ctx.user_dept_mask,
                        use_clip=clip_use,
                        clip_top_k=clip_top_k,
                        top_k_per_path=recall_top_k,
                        rrf_weights=rrf_weights,
                        on_degradation=_mark_recall_degraded,
                    )
                    ctx.recall_results = recall_outcome.results
                    ctx.retrieval_agreement_score = recall_outcome.agreement_score
                ctx.recall_results = filter_release_candidates(
                    ctx.recall_results, config.get("knowledge_version_epoch", "default")
                )
                ctx.record_timing("parallel_recall", (time.time() - t_recall) * 1000)

                # 图谱检索的类型化结果：它与扁平召回列表分开保存，CrossEncoder
                # 的排序不会覆盖或丢弃图谱事实与规则判定。
                #
                # 该结果来自本次 execute() 的返回值，不来自召回管理器的共享实例
                # 属性：管理器是进程级单例、同时服务多个请求，共享实例属性会让
                # 上一个请求的图谱事实被下一个请求读到（权限泄露），并发时还会
                # 互相串扰。未启用图谱路的请求这里恒为 None，不存在残留结果。
                graph_result = recall_outcome.graph_result if recall_outcome is not None else None
                if graph_result is not None:
                    ctx.graph_result = graph_result
                    if getattr(graph_result, "degraded", False):
                        self._mark_graph_degraded(
                            ctx,
                            f"graph_retrieval_degraded:{getattr(graph_result, 'degraded_reason', '') or 'retrieval_degraded'}",
                        )

                # PRD §12: Track CLIP sync timeout
                ctx.clip_sync_timeout = clip_use and not any(r.source == "clip_visual" for r in ctx.recall_results)

                # GAP-19: CLIP 异步补充召回（PRD §4.5）— 主链路返回后后台执行
                # 结果存入 session.async_clip_results，供下一轮多轮对话预热复用
                if clip_use and not industrial_enabled():
                    try:
                        session_state_for_clip = SessionState.for_identity(
                            ctx.session_id,
                            ctx.user_id,
                            ctx.user_role_mask,
                            ctx.user_dept_mask,
                            config.get("knowledge_version_epoch", "default"),
                        )
                        clip_qdrant_filter = self._build_clip_filter(ctx)
                        # M-5: 使用共享线程池
                        clip_pool = self._clip_pool
                        clip_future = clip_pool.submit(
                            self.parallel_recall.recall_async_clip,
                            query=ctx.rewrite_result.rewritten_query,
                            qdrant_filter=clip_qdrant_filter,
                            session=session_state_for_clip,
                            user_role_mask=ctx.user_role_mask,
                            user_dept_mask=ctx.user_dept_mask,
                        )
                        # 不阻塞主流程：设置超时后放弃
                        try:
                            async_clip_results = clip_future.result(timeout=0.5)
                            if async_clip_results:
                                ctx.clip_async_hit = True
                                logger.info(f"CLIP 异步补召回完成: {len(async_clip_results)} 条")
                        except (concurrent.futures.TimeoutError, Exception):
                            ctx.clip_async_hit = False
                            logger.debug("CLIP 异步补召回超时或失败（不影响主流程）")
                    except Exception as e:
                        logger.debug(f"CLIP 异步补召回启动失败: {e}")

                # ⑧-b BLIP 在线按需触发（PRD §6）
                # 当 CLIP 召回返回图像结果且查询涉及视觉内容时，生成图像描述增强检索结果
                t_blip = time.time()
                with tracer.trace("blip_inference") if tracer else contextlib.nullcontext():
                    try:
                        if not industrial_enabled():
                            self._maybe_trigger_blip(ctx)
                    except Exception as e:
                        logger.debug(f"BLIP 触发跳过: {e}")
                ctx.record_timing("blip_inference", (time.time() - t_blip) * 1000)

                # ⑨ Union 稳定去重：加权 RRF 已且仅已在 parallel_recall 内完成一次，
                # 此处只折叠 ES Fallback 追加的补召回，不重算分数、不重排
                ctx.union_recall_set = self._union_dedup(ctx.recall_results)

                # ⑩ BiEncoder 宽保留（Top150）
                t_bi = time.time()
                with tracer.trace("bi_encoder") if tracer else contextlib.nullcontext():
                    ctx.rerank_results = self.bi_encoder.rerank(
                        query=ctx.rewrite_result.rewritten_query,
                        candidates=ctx.union_recall_set,
                        top_k=150,
                    )
                ctx.record_timing("bi_encoder", (time.time() - t_bi) * 1000)

                # ⑪ CrossEncoder Ensemble（GPU 批处理）
                t_ce = time.time()
                with tracer.trace("cross_encoder_ensemble") if tracer else contextlib.nullcontext():
                    ctx.rerank_results = self.cross_encoder_ensemble.rerank(
                        query=ctx.rewrite_result.rewritten_query,
                        candidates=ctx.rerank_results,
                        top_k=config["retrieval"]["cross_encoder"]["final_top_k"],
                        ctx=ctx,
                    )
                ctx.record_timing("cross_encoder_ensemble", (time.time() - t_ce) * 1000)

                # ⑪-b 检索证据注入信号扫描（单卡点，见 _apply_injection_containment）
                t_is = time.time()
                with tracer.trace("injection_scan") if tracer else contextlib.nullcontext():
                    self._apply_injection_containment(ctx)
                ctx.record_timing("injection_scan", (time.time() - t_is) * 1000)

                if ctx.injection_refused:
                    ctx.final_response = INJECTION_REFUSAL_RESPONSE
                    return ctx.final_response

                # GAP-20: 将 CLIP 贡献度从 Rerank 结果传递到 ctx，供 MetricsCollector 采集
                if ctx.rerank_results:
                    ctx.clip_contribution_ratio = getattr(ctx.rerank_results[0], "_clip_contribution_ratio", 0.0)

                # ⑫ Evidence Ensemble Gate（投票机制，readme 7.4）
                t_eg = time.time()
                with tracer.trace("evidence_gate") if tracer else contextlib.nullcontext():
                    # 应用 A/B 实验覆盖（权重 / 阈值）
                    evidence_weights = ab_overrides.get("evidence_gate_weights")
                    evidence_thresholds = ab_overrides.get("evidence_gate_thresholds")
                    # PRD §4.4: Rewrite 降级时 Evidence Gate 进入保守模式（阈值 ≥0.8）
                    ctx.evidence_result = self.evidence_gate.evaluate(
                        query=ctx.rewrite_result.rewritten_query,
                        # Explicit failed inference cannot be used as generation evidence.
                        rerank_results=(
                            [] if ctx.ce_stage_provenance == "deterministic_fallback" else ctx.rerank_results
                        ),
                        retrieval_agreement_score=ctx.retrieval_agreement_score,
                        weights_override=evidence_weights,
                        thresholds_override=evidence_thresholds,
                        conservative_mode=is_fallback,
                    )
                ctx.record_timing("evidence_gate", (time.time() - t_eg) * 1000)

                # 记录 A/B 实验指标
                if ctx.ab_experiment:
                    try:
                        self.ab_platform.record_metric(
                            experiment_id=ctx.ab_experiment,
                            user_id=ctx.user_id,
                            metric_name="evidence_score",
                            value=ctx.evidence_result.evidence_score,
                        )
                        self.ab_platform.record_metric(
                            experiment_id=ctx.ab_experiment,
                            user_id=ctx.user_id,
                            metric_name="latency_ms",
                            value=ctx.get_total_latency_ms(),
                        )
                    except Exception as exc:
                        logger.debug("Could not record A/B experiment metrics: %s", exc)

                # ⑬ 根据 Evidence Gate 决策分支
                decision = ctx.evidence_result.decision
                if decision == "reject":
                    log_audit_event(
                        event_type="request_rejected",
                        request_id=ctx.request_id,
                        user_id=ctx.user_id,
                        user_role_mask=ctx.user_role_mask,
                        reject_reason=f"evidence_gate_{decision}_score={ctx.evidence_result.evidence_score:.3f}",
                        query=ctx.user_input,
                        business_type=ctx.rewrite_result.business_type if ctx.rewrite_result else "",
                    )
                    ctx.final_response = EVIDENCE_REFUSAL_RESPONSE
                    return ctx.final_response

                # 证据锁定
                ctx.evidence_locked_doc_ids = [r.doc_id for r in ctx.evidence_result.top_docs[:3]]

                # ⑬ LLM 生成（含 KV 降级适配 + Prefix Caching 保护）
                t_gen = time.time()
                with tracer.trace("generation") if tracer else contextlib.nullcontext():
                    # PRD §9 Prefix Caching 保护: max_tokens 不变，由流式截断控制输出长度
                    effective_max_tokens = self.admission.get_effective_max_tokens(
                        ctx.max_output_tokens, admission_reason
                    )
                    truncation_tokens = self.admission.get_truncation_tokens(ctx.max_output_tokens, admission_reason)
                    force_downgrade = self.admission.should_force_downgrade(admission_reason)
                    effective_model = "simple" if force_downgrade else target_tier

                    ctx.generation_result = self.llm_client.generate(
                        ctx=ctx,
                        target_model=effective_model,
                        max_tokens=effective_max_tokens,
                    )

                    # PRD §9: 应用层流式截断（不修改 vLLM max_tokens）
                    if truncation_tokens and ctx.generation_result.answer:
                        answer = ctx.generation_result.answer
                        if len(answer) > truncation_tokens:
                            ctx.generation_result.answer = answer[:truncation_tokens] + "…"
                            ctx.generation_result.has_more = True
                ctx.record_timing("generation", (time.time() - t_gen) * 1000)

                # ⑭ Answer Plan 结构化增强（PRD §4.6）
                # 若生成内容被截断，尝试二阶段：先生成大纲，再续写填充
                if ctx.generation_result.has_more:
                    ctx.generation_result = self._try_structured_continuation(
                        ctx, effective_model, ctx.max_output_tokens
                    )

                # ⑮ Answer Gate（NLI 校验）
                t_ag = time.time()
                with tracer.trace("answer_gate") if tracer else contextlib.nullcontext():
                    ctx.answer_gate_result = self.answer_gate.verify(
                        answer=ctx.generation_result.answer,
                        top_doc=ctx.rerank_results[0] if ctx.rerank_results else None,
                        is_regulation=(business_type == "regulation" or industrial_enabled()),
                        evidence_docs=ctx.rerank_results[:3],
                    )
                ctx.record_timing("answer_gate", (time.time() - t_ag) * 1000)

                if not ctx.answer_gate_result.passed:
                    log_audit_event(
                        event_type="request_rejected",
                        request_id=ctx.request_id,
                        user_id=ctx.user_id,
                        user_role_mask=ctx.user_role_mask,
                        reject_reason=f"answer_gate_rejected;nli_contradiction_score={ctx.answer_gate_result.nli_contradiction_score:.3f}",
                        query=ctx.user_input,
                        business_type=ctx.rewrite_result.business_type if ctx.rewrite_result else "",
                    )
                    # No answer was produced, so there is no evidence supporting one.
                    # `evidence_locked_doc_ids` was already populated above, and the API
                    # returns it unconditionally — without this the refusal response
                    # would still name the documents that were retrieved. The Evidence
                    # Gate rejection path returns earlier and never had that problem;
                    # this keeps the two refusals consistent.
                    ctx.evidence_locked_doc_ids = []
                    ctx.final_response = EVIDENCE_REFUSAL_RESPONSE
                    return ctx.final_response

                # ⑯ 输出
                if industrial_enabled():
                    accepted = filter_release_candidates(
                        ctx.rerank_results[:3], config.get("knowledge_version_epoch", "default")
                    )
                    if len(accepted) != len(ctx.rerank_results[:3]):
                        ctx.evidence_locked_doc_ids = []
                        ctx.final_response = "知识证据已失效，请重新查询。"
                        return ctx.final_response
                ctx.final_response = ctx.generation_result.answer

                # ⑰ 写入缓存
                self._write_cache(ctx)

                # ⑱ 更新会话
                session = SessionState.for_identity(
                    ctx.session_id,
                    ctx.user_id,
                    ctx.user_role_mask,
                    ctx.user_dept_mask,
                    config.get("knowledge_version_epoch", "default"),
                )
                session.add_round(ctx.user_input, ctx.final_response, ctx.rewrite_result)
                session.lock_evidence(ctx.evidence_locked_doc_ids)

                return ctx.final_response

            except InfrastructureError as e:
                # PRD §8: 基础设施故障 → HTTP 503（由上层 API 捕获并返回 503）
                logger.error(f"基础设施故障: {e.service} - {e}")
                ctx.degraded = True
                ctx.fallback_reason = f"infrastructure:{e.service}:{e}"
                ctx.final_response = "系统服务暂时不可用，请稍后重试。"
                raise  # 重新抛出，让 API 层返回 HTTP 503

            except Exception as e:
                # PRD §8: 业务逻辑异常 → HTTP 200 + 结构化拒答
                logger.error(f"管线异常: {e}", exc_info=True)
                ctx.degraded = True
                ctx.fallback_reason = str(e)
                ctx.final_response = "系统处理出现异常，请稍后重试。"
                return ctx.final_response

            finally:
                ctx.record_timing("total", (time.time() - t_total) * 1000)
                # KV 准入控制释放
                self.admission.release(ctx.request_id)
                logger.info(
                    f"[{ctx.request_id}] 完成 | "
                    f"总耗时={ctx.get_total_latency_ms():.0f}ms | "
                    f"缓存={ctx.cache_hit_level} | "
                    f"降级={ctx.degraded} | "
                    f"各阶段={ctx.stage_timings}"
                )
        finally:
            if trace_ctx:
                trace_ctx.__exit__(None, None, None)

    # ─── 内部辅助方法 ────────────────────────────────────────

    def _read_cache_after_rewrite(self, ctx) -> bool:
        """Only reuse after Rewrite resolved context requirements and identity.

        Contextual answers may incorporate a previous answer from the same
        principal. Never share them by bare session ID or across anonymous
        requests with unknown ownership.
        """
        if industrial_enabled():
            ctx.cache_hit_level = "DISABLED_RELEASE_REVALIDATION"
            return False
        rewrite = ctx.rewrite_result
        if rewrite is None or rewrite.fallback:
            return False
        if ctx.image_path or ctx.ab_experiment or ctx.degraded:
            ctx.cache_hit_level = "DISABLED_REQUEST_POLICY"
            return False
        if rewrite.business_type == "regulation":
            ctx.cache_hit_level = "DISABLED_REGULATION"
            return False
        context_dependent = bool(rewrite.requires_context)
        if context_dependent and (not ctx.user_id or not ctx.session_id):
            ctx.cache_hit_level = "DISABLED_UNSCOPED"
            return False
        cache_key = self._build_cache_key(ctx)
        if context_dependent:
            cache_key = self._scope_cache_key_to_session(
                cache_key, ctx.session_id, ctx.user_id, access_scope=self._session_access_scope(ctx)
            )
            layer = "L2_SESSION"
        else:
            layer = "L1" if (ctx.user_role_mask == 0 and ctx.user_dept_mask == 0) else "L2"
        cached = self.cache.get(cache_key, ctx.user_role_mask, ctx.user_dept_mask)
        if not isinstance(cached, dict) or not isinstance(cached.get("answer"), str):
            ctx.cache_hit_level = "MISS"
            return False
        ctx.cache_hit_level = layer
        ctx.final_response = cached["answer"]
        ctx.record_timing("cache_hit", 0)
        return True

    def _build_cache_key(self, ctx) -> str:
        """
        缓存 Key 统一构造（readme 10.2）

        cache_key = hash(normalized_query + embedding_version + knowledge_version_epoch
                         + prompt_version + schema_fingerprint + role_mask + dept_mask)

        PRD §10.2: schema_version 与 API 响应结构强绑定。此处使用
        基于 API response model 字段的 SHA-256 fingerprint 替代静态
        schema_version，确保 API 结构变更时缓存自动隔离。
        """
        import hashlib as _hl

        from api.models import ChatResponse, QueryResponse

        rewrite_q = ctx.rewrite_result.rewritten_query if ctx.rewrite_result else ctx.user_input

        # PRD §10.2: schema fingerprint — 基于 response model 字段哈希
        schema_fields = sorted(QueryResponse.model_fields.keys()) + sorted(ChatResponse.model_fields.keys())
        schema_fingerprint = _hl.sha256("|".join(schema_fields).encode()).hexdigest()[:12]

        key_data = {
            "q": rewrite_q,
            "ev": config["embedding"]["text"]["model_path"],  # embedding_version
            "ke": config.get("knowledge_version_epoch", "default"),
            "pv": config["generation"]["prompt_version"],
            # Separate cached answers across ranking/calibration and gate policy changes.
            "ranking_policy": "ce-monotone-v1",
            "ranking_config": config.get("retrieval", {}),
            "sf": schema_fingerprint,  # PRD §10.2: schema fingerprint
            "rm": ctx.user_role_mask,
            "dm": ctx.user_dept_mask,
        }
        return hashlib.sha256(json.dumps(key_data, sort_keys=True).encode()).hexdigest()

    @staticmethod
    def _session_access_scope(ctx) -> str:
        from core.pipeline_context import SessionState

        return SessionState.scope_fingerprint(
            ctx.user_role_mask, ctx.user_dept_mask, config.get("knowledge_version_epoch", "default")
        )

    @staticmethod
    def _scope_cache_key_to_session(
        cache_key: str, session_id: str | None, owner_id: str | None, *, access_scope: str = ""
    ) -> str:
        """Contextual cache identity includes BOTH session and authenticated owner.

        A session ID may be caller-supplied/reused. Refuse to produce a key
        unless a nonempty owner and session are available.
        """
        if not session_id or not owner_id:
            raise ValueError("Contextual cache requires both owner_id and session_id")
        from core.pipeline_context import SessionState

        session = SessionState.get_or_create(session_id, owner_id=owner_id, access_scope=access_scope)
        # The same prompt may refer to a DIFFERENT entity after another turn.
        # Hash current conversation content; never embed raw text in cache keys.
        rounds = [
            {"query": row.get("user_input", ""), "answer": row.get("response", "")}
            for row in session.dialog_rounds[-session.max_rounds :]
        ]
        history_fingerprint = hashlib.sha256(
            json.dumps(rounds, ensure_ascii=False, sort_keys=True).encode()
        ).hexdigest()
        scoped = {
            "base": cache_key,
            "sid": session_id,
            "owner": owner_id,
            "access_scope": access_scope,
            "history": history_fingerprint,
        }
        return hashlib.sha256(json.dumps(scoped, sort_keys=True).encode()).hexdigest()

    @staticmethod
    def _mark_graph_degraded(ctx, reason: str) -> None:
        ctx.degraded = True
        existing = ctx.fallback_reason or ""
        if reason not in existing:
            ctx.fallback_reason = f"{existing};{reason}" if existing else reason

    def _decide_graph_path(self, ctx):
        """Decide whether this request should use the graph retrieval path.

        The decision is deliberately conservative. The graph path is used only
        when

        * the graph capability is enabled in the configuration, and
        * the graph database is reachable, and
        * the question links to at least one entity that exists in the graph.

        A question that does not link to an entity keeps the existing
        retrieval path untouched. A graph-store outage is recorded as a
        request degradation so the shared answer cache is bypassed.
        """
        if not graph_capability_enabled(config):
            return None
        try:
            manager = self.parallel_recall
            retriever = manager.graph_retriever
            decision = retriever.route(ctx.rewrite_result.rewritten_query)
        except Exception as exc:
            logger.debug(f"graph path unavailable, keeping the document path: {exc}")
            self._mark_graph_degraded(ctx, f"graph_retrieval_unavailable:{type(exc).__name__}")
            return None
        if decision.degraded:
            self._mark_graph_degraded(
                ctx,
                f"graph_retrieval_degraded:{decision.degraded_reason or 'route_degraded'}",
            )
            return None
        if not decision.uses_graph:
            return None
        return decision

    def _build_clip_filter(self, ctx):
        """构建 CLIP 异步召回的 Qdrant Filter（与文本一致遵循 active epoch）"""
        from auth.bitmask_rbac import build_qdrant_image_filter

        active_epoch = config.get("knowledge_version_epoch", "default")
        return build_qdrant_image_filter(ctx.user_role_mask, ctx.user_dept_mask, active_epoch)

    def _apply_injection_containment(self, ctx) -> None:
        """扫描 rerank 结果中的注入信号，并把处置结果写回 ``ctx``。

        这是注入控制在检索侧唯一的卡点：位于 cross-encoder rerank 之后、
        evidence gate 之前，因此 evidence 评分、``evidence_locked_doc_ids`` 与
        ``_format_evidence`` 都只看到本方法留下的文档集合。

        处置是单次请求、非持久化的分级动作：默认配置下单个签名命中只产生
        审计 flag，不改变检索结果。审计记录只写 ``doc_id``、动作与签名类别名，
        绝不记录文档原文或命中片段。
        """
        from retrieval.injection_scan import InjectionScanPolicy, scan_evidence

        policy = InjectionScanPolicy.from_config(config.get("retrieval", {}).get("injection_scan"))
        outcome = scan_evidence(ctx.rerank_results, policy=policy)

        ctx.rerank_results = outcome.kept
        ctx.injection_signatures_hit = sorted(set(outcome.signatures_hit))
        ctx.injection_scanned = outcome.scanned
        ctx.injection_quarantined_doc_ids = [doc.doc_id for doc in outcome.removed]
        ctx.injection_downweighted_doc_ids = [doc.doc_id for doc in outcome.downweighted]
        ctx.injection_flagged_doc_ids = [doc.doc_id for doc in outcome.flagged]
        ctx.injection_refused = outcome.refuse

        for doc in outcome.removed:
            self._log_injection_audit(ctx, doc.doc_id, QUARANTINE)
        for doc in outcome.downweighted:
            self._log_injection_audit(ctx, doc.doc_id, DOWNWEIGHT)
        for doc in outcome.flagged:
            self._log_injection_audit(ctx, doc.doc_id, FLAG)
        if outcome.refuse:
            self._log_injection_audit(ctx, "", REFUSE)

        logger.info(
            "Injection scan: kept=%d quarantined=%d downweighted=%d flagged=%d signatures=%s",
            len(outcome.kept),
            len(outcome.removed),
            len(outcome.downweighted),
            len(outcome.flagged),
            ctx.injection_signatures_hit,
        )

    def _log_injection_audit(self, ctx, doc_id: str, action: str) -> None:
        """记录一条注入处置审计事件，只包含安全标识符与固定词表。"""
        log_audit_event(
            event_type="retrieval_injection_detected",
            request_id=ctx.request_id,
            user_id=ctx.user_id,
            user_role_mask=ctx.user_role_mask,
            query=ctx.user_input,
            business_type=ctx.rewrite_result.business_type if ctx.rewrite_result else "",
            reject_reason=action,
            extra={
                "doc_id": doc_id,
                "injection_action": action,
                "signatures": ctx.injection_signatures_hit,
            },
        )

    def _check_admission(self, ctx) -> tuple[bool, str, str]:
        """KV 准入控制检查 — 返回 (admitted, reason, priority)"""
        input_tokens = len(ctx.user_input)
        business_type = ctx.rewrite_result.business_type if ctx.rewrite_result else "general"
        admitted, reason, priority = self.admission.admit(
            ctx.request_id, input_tokens, ctx.max_output_tokens, business_type
        )
        ctx.kv_pressure_at_entry = self.admission.get_pressure()
        ctx._admission_admitted = bool(admitted)
        return admitted, reason, priority

    def _handle_rejection(self, ctx, reason: str) -> str:
        """处理准入拒绝 - 按优先级降级（PRD §5.2.5 / §9 + 审计拦截原因记录）"""
        ctx._admission_admitted = False
        # PRD §9: P2 极端过载返回 503
        if reason in ("critical_p2_rejected",):
            # The status travels out of band on `http_status_override`, not inside
            # `final_response`: the route serialises `final_response` into
            # `QueryResponse.answer: str`, so a JSONResponse stored there fails
            # response validation and the caller gets a 500 instead of the 503
            # this branch documents.
            ctx.http_status_override = (
                503,
                {
                    "error": "SERVICE_OVERLOADED",
                    "detail": "系统负载过高，请稍后重试。",
                    "retry_after": 30,
                },
            )
            ctx.final_response = "系统负载过高，请稍后重试。"
            log_audit_event(
                event_type="request_rejected_503",
                request_id=ctx.request_id,
                user_id=ctx.user_id,
                user_role_mask=ctx.user_role_mask,
                reject_reason=reason,
                query=ctx.user_input,
                business_type=ctx.rewrite_result.business_type if ctx.rewrite_result else "",
            )
            return ctx.final_response

        if reason == "critical":
            msg = "系统负载过高，已降级模型以保证服务可用。"
        elif reason == "critical_p1_queued":
            msg = "系统繁忙，请求已加入队列，请稍候。"
        elif reason == "soft_stop":
            msg = "系统繁忙，正在排队处理您的请求，请稍候。"
        elif reason == "downgrade_to_4b":
            msg = "系统负载较高，已切换至轻量模型处理。"
        else:
            msg = "系统当前无法处理此请求，请稍后重试。"

        # 审计日志：记录拦截原因（PRD §11）
        log_audit_event(
            event_type="request_rejected",
            request_id=ctx.request_id,
            user_id=ctx.user_id,
            user_role_mask=ctx.user_role_mask,
            reject_reason=f"admission_{reason}",
            query=ctx.user_input,
            business_type=ctx.rewrite_result.business_type if ctx.rewrite_result else "",
        )
        return msg

    @staticmethod
    def _fallback_rewrite(user_input: str):
        """Query Rewrite 失败降级（readme 4.4）- BERT 意图分类 + 增强规则分类"""
        from core.pipeline_context import QueryRewriteResult

        # 从 config.json 读取领域关键词
        _domain_kw = config.get("domain_keywords", {})
        regulation_keywords = _domain_kw.get(
            "regulation", ["法规", "合规", "标准", "备案", "许可", "标准号", "GB", "禁用"]
        )
        development_keywords = _domain_kw.get("development", ["配方", "研发", "工艺", "制备", "合成"])
        ingredient_keywords = _domain_kw.get("ingredient", ["成分", "INCI", "功效", "浓度", "含量", "添加量"])

        business_type = "general"
        intent = "general"

        # PRD §4.4: 结构兜底先尝试 BERT 意图分类器
        bert_score = 0.0
        try:
            from models.complexity_evaluator import ComplexityEvaluator

            # 创建独立的 BERT 评估器实例做意图分类
            evaluator = ComplexityEvaluator()
            is_complex = evaluator.evaluate(user_input)
            if is_complex:
                # 复杂查询进一步用关键词细化
                if any(kw in user_input for kw in regulation_keywords):
                    business_type = "regulation"
                    intent = "compliance"
                else:
                    business_type = "development"
                    intent = "formulation"
                bert_score = 0.7
        except Exception as exc:
            logger.debug("BERT rewrite fallback unavailable: %s", exc)

        # PRD §4.4: BERT 分类未命中时降级为关键词规则
        if bert_score == 0:
            regulation_score = sum(1 for kw in regulation_keywords if kw in user_input)
            development_score = sum(1 for kw in development_keywords if kw in user_input)
            ingredient_score = sum(1 for kw in ingredient_keywords if kw in user_input)

            if regulation_score >= 1:
                business_type = "regulation"
                intent = "compliance"
            elif development_score >= 1:
                business_type = "development"
                intent = "formulation"
            elif ingredient_score >= 1:
                business_type = "development"
                intent = "ingredient"

        return QueryRewriteResult(
            rewritten_query=user_input,
            business_type=business_type,
            intent=intent,
            requires_context=True,
            confidence=0.3 if bert_score == 0 else 0.5,
            fallback=True,
        )

    def _record_clip_centroid_component(self, status: str, score: float) -> None:
        """Record the third discriminator component's status.

        An unavailable centroid is *not* a routing failure: keyword and intent routing
        still decide, which is exactly the fail-open behaviour the PRD describes. What
        must not happen is the component being silently indistinguishable from a
        genuine zero similarity, so the status is emitted as its own series.
        """
        try:
            from common.tracing import get_metrics

            metrics = get_metrics()
            metrics.increment(f"clip.centroid_component.{status}")
            metrics.observe_histogram("clip.centroid_component.score", float(score))
        except Exception:
            # Telemetry must never change the routing decision.
            logger.debug("CLIP 质心分量指标记录失败", exc_info=True)

    def _should_use_clip_sync(self, rewrite_result) -> tuple[bool, int]:
        """
        CLIP 判别式三档同步路由（PRD §4.5）

        三分量判别器：
        1. keyword_rule_score: 关键词规则评分
        2. bert_classifier_score: BERT 意图分类评分（或规则代理）
        3. centroid_similarity: Query 向量与图像库质心的相似度

        Returns:
            (use_clip, top_k): 是否启用 CLIP + 对应 top_k
            score >= high_threshold → (True, 50)  全量同步
            low_threshold <= score < high_threshold → (True, 20)  低成本同步
            score < low_threshold → (False, 0)  跳过
        """
        # 从 config 读取 CLIP 路由阈值（可调，提升视觉查询覆盖率）
        clip_cfg = config.get("clip_sync", {})
        threshold_high = clip_cfg.get("threshold_high", 0.50)
        threshold_low = clip_cfg.get("threshold_low", 0.20)
        # 从 config.json 读取视觉关键词（回退到内置默认词表）
        visual_keywords = set(
            config.get("domain_keywords", {}).get(
                "visual",
                [
                    "图片",
                    "包装",
                    "外观",
                    "照片",
                    "扫描",
                    "标签",
                    "成分表",
                    "配方",
                    "图像",
                    "图像识别",
                    "OCR",
                    "说明书",
                    "瓶身",
                    "外盒",
                ],
            )
        )
        query_text = rewrite_result.rewritten_query if rewrite_result else ""
        keyword_hits = sum(1 for kw in visual_keywords if kw in query_text)
        keyword_score = min(keyword_hits * 0.3, 1.0)

        intent = rewrite_result.intent if rewrite_result else "general"
        intent_score = 0.3 if intent in ("formulation", "ingredient") else 0.0

        # PRD §4.5 第三分量: query_emb vs image_centroid_sim
        #
        # 两侧必须同处 CLIP 联合空间。图像质心来自 rag_image_512（512d），因此查询侧
        # 必须用 CLIP 文本编码器（512d），而不是 BGE 文本编码器（768d）：后者与质心
        # 维度不同，np.dot 会抛 ValueError 并被吞成 0.0，使该分量永久失效。
        centroid_score = 0.0
        centroid_status = "ok"
        centroid = None
        try:
            centroid, centroid_status = self.embedding_service.image_centroid_with_status()
        except Exception as exc:
            centroid_status = "centroid_unavailable"
            logger.warning("图像质心获取失败: %s", type(exc).__name__)

        if centroid is not None:
            try:
                # CLIP 文本向量与 CLIP 图像向量共享一个投影空间，这是 CLIP 的定义。
                from models.embedding_service import clip_cosine_similarity

                query_emb = self.embedding_service.encode_text_clip(query_text)
                centroid_score = clip_cosine_similarity(query_emb, centroid)
                centroid_score = max(centroid_score, 0.0)
                centroid_status = "ok"
            except ValueError as exc:
                # 维度不一致或零范数：不截断、不补零、不伪造一个 0.0 评分冒充正常结果。
                centroid_status = "incompatible_vectors"
                centroid_score = 0.0
                logger.warning("CLIP 质心分量不可计算: %s", exc)
            except Exception as exc:
                # 模型不可用 / 权重缺失等。与「无命中」区分记录。
                centroid_status = "clip_encode_unavailable"
                centroid_score = 0.0
                logger.warning("CLIP 查询编码失败: %s", type(exc).__name__)
        elif centroid_status != "no_image_vectors":
            logger.warning("图像质心不可用: %s", centroid_status)

        self._record_clip_centroid_component(centroid_status, centroid_score)

        score = max(keyword_score, intent_score, centroid_score)
        logger.debug(
            f"CLIP 路由评分: keyword={keyword_score:.1f}, intent={intent_score:.1f}, "
            f"centroid={centroid_score:.1f}, total={score:.1f}"
        )

        if score >= threshold_high:
            return True, 50  # 全量同步
        elif score >= threshold_low:
            return True, 20  # 低成本同步
        else:
            return False, 0  # 跳过

    @staticmethod
    def _union_dedup(recall_results: list) -> list:
        """
        Union 去重：保留 `parallel_recall` 融合结果的内容与排序（PRD §7.1）

        融合只发生一次，在 `retrieval/parallel_recall.py` 的 `rrf_fusion` 里：
        逐路查询感知权重（`_build_rrf_weights` 算出的法规类 BM25 1.5、视觉类 CLIP 2.0）
        在那一步生效，之后不再有任何一层重算分数或重排。

        此处唯一的职责是折叠 ES Fallback 的补召回结果：Fallback 在融合**之后**追加到
        `all_results`，因此可能与已融合的 `doc_id` 重复。首次出现优先，所以融合结果一定
        排在同 `doc_id` 的 Fallback 结果之前。
        """
        seen_doc_ids: set[str] = set()
        deduped: list = []
        for r in recall_results:
            if r.doc_id in seen_doc_ids:
                continue
            seen_doc_ids.add(r.doc_id)
            deduped.append(r)
        return deduped

    @staticmethod
    def _build_rrf_weights(
        business_type: str,
        is_visual_relevant: bool,
    ) -> dict[str, float]:
        """Map semantic config weights to concrete recall paths and apply query boosts.

        这是查询感知权重的**唯一**产生点，产出直接交给
        `ParallelRecallManager.execute(rrf_weights=...)` → `rrf_fusion` 消费。
        返回的 key 必须与 `retrieval/parallel_recall.py` 注册到 `path_results` 的
        路径名逐字一致，否则该路的权重会被 `rrf_fusion` 静默忽略。
        """
        base = (
            config.get("retrieval", {})
            .get("rrf", {})
            .get(
                "weights",
                {"w_text": 1.0, "w_clip": 1.0, "w_ocr": 0.8},
            )
        )
        text_weight = base.get("w_text", 1.0)
        weights = {
            "dense_bge": base.get("dense_bge", text_weight),
            "bm25_es": base.get("bm25_es", text_weight),
            "clip_visual": base.get("clip_visual", base.get("w_clip", 1.0)),
            "rewrite_variants": base.get("rewrite_variants", text_weight),
            "graph_retrieval": base.get("graph_retrieval", base.get("graph", text_weight)),
        }
        if business_type == "regulation":
            weights["bm25_es"] = 1.5
        if is_visual_relevant:
            weights["clip_visual"] = 2.0
        return weights

    def _maybe_trigger_blip(self, ctx):
        """
        BLIP 在线按需触发（PRD §6）

        触发条件（Rule + BERT 双路决策）：
        1. CLIP 召回返回了带 image_uri 的图像结果 → 直接触发
        2. 关键词规则评分 >= 0.6 → 触发
        3. BERT 意图分类评分 >= 0.6 → 触发

        触发后：
        - 对 top 图像生成 BLIP 描述（≤120ms）
        - 将描述追加到对应 RecallResult.content 中
        - 为 LLM 提供图像内容的文字理解
        """
        # 检查是否有 CLIP 图像召回结果
        clip_results = [r for r in ctx.recall_results if r.source == "clip_visual"]
        has_image_results = bool(clip_results)

        # 检查视觉相关关键词
        query_text = ctx.rewrite_result.rewritten_query if ctx.rewrite_result else ctx.user_input
        business_type = ctx.rewrite_result.business_type if ctx.rewrite_result else "general"
        intent = ctx.rewrite_result.intent if ctx.rewrite_result else "general"

        # BLIP 触发决策
        should_trigger = self.blip_detector.should_trigger(
            query=query_text,
            business_type=business_type,
            intent=intent,
            has_image_results=has_image_results,
        )

        # 统计触发率
        self.blip_service._total_count += 1
        if not should_trigger:
            return

        self.blip_service._trigger_count += 1
        ctx.blip_triggered = True
        logger.info(f"BLIP 触发: query={query_text[:50]}..., image_results={len(clip_results)}")

        # 收集需要生成描述的图像 URI
        image_uris = []
        for r in clip_results:
            uri = r.metadata.get("image_uri", "")
            if uri:
                image_uris.append(uri)

        if not image_uris:
            return

        # 限制处理数量（控制延迟）
        max_images = config.get("blip", {}).get("max_images_per_request", 5)
        image_uris = image_uris[:max_images]

        # 生成 BLIP 描述
        captions = self.blip_service.generate_captions_batch(
            image_uris=image_uris,
            query=query_text,
        )

        # 将描述追加到对应的 RecallResult.content
        for r in clip_results:
            uri = r.metadata.get("image_uri", "")
            if uri and uri in captions:
                caption = captions[uri]
                r.content = f"{r.content}\n[BLIP图像描述] {caption}" if r.content else f"[BLIP图像描述] {caption}"
                logger.debug(f"BLIP 描述追加: doc_id={r.doc_id}, caption={caption[:80]}...")

    def _try_structured_continuation(self, ctx, target_model: str, max_tokens: int):
        """
        Answer Plan 结构化增强（PRD §4.6）

        当首段生成被截断时，二阶段续写：
        1. 首先生成结构化大纲（PRD: outline + answer 格式）
        2. 根据大纲定位已完成章节，模型仅补充剩余章节内容
        3. 通过 generate_continuation 填充
        """
        from core.pipeline_context import GenerationResult, SessionState

        try:
            session_state = SessionState.for_identity(
                ctx.session_id,
                ctx.user_id,
                ctx.user_role_mask,
                ctx.user_dept_mask,
                config.get("knowledge_version_epoch", "default"),
            )

            # PRD §4.6: 法规类强制启用 Answer Plan — 首次截断后生成大纲
            business_type = ctx.rewrite_result.business_type if ctx.rewrite_result else "general"
            if business_type == "regulation" and not ctx.generation_result.answer_outline:
                # 生成结构化大纲
                outline = self._generate_outline(ctx, target_model)
                if outline:
                    ctx.generation_result.answer_outline = outline
                    logger.info(f"Answer Plan 大纲生成: {outline}")

            continuation = self.llm_client.generate_continuation(
                ctx=ctx,
                session_state=session_state,
                already_generated=ctx.generation_result.answer,
                target_model=target_model,
                max_tokens=max_tokens,
            )
            # 合并两段内容
            merged_answer = ctx.generation_result.answer + continuation.answer
            return GenerationResult(
                answer=merged_answer,
                model_used=ctx.generation_result.model_used,
                max_tokens=max_tokens,
                has_more=continuation.has_more,
                session_id=ctx.session_id,
                answer_outline=ctx.generation_result.answer_outline,
            )
        except Exception as e:
            logger.warning(f"结构化续写失败，使用首段结果: {e}")
            return ctx.generation_result

    def _generate_outline(self, ctx, target_model: str) -> list[str]:
        """
        PRD §4.6: 生成结构化大纲

        要求模型输出 outline 列表，后续续写时按大纲定位未完成章节。
        """
        try:
            messages = self.llm_client._build_messages(ctx)
            messages.append(
                {
                    "role": "user",
                    "content": (
                        "请根据已提供的证据，列出回答此问题的结构化大纲（JSON 格式）。\n"
                        '格式: {"outline": ["章节1", "章节2", ...]}\n'
                        "仅输出 JSON，不要输出其他内容。"
                    ),
                }
            )

            endpoint_key = self.llm_client._resolve_endpoint(target_model)
            router_result = self.llm_client.router.route_chat(
                endpoint_key,
                messages=messages,
                max_tokens=128,
                temperature=0.0,
            )
            if isinstance(router_result, dict):
                answer = router_result.get("content", "")
            elif isinstance(router_result, str):
                answer = router_result
            else:
                answer = ""
            if not isinstance(answer, str):
                answer = ""

            # 解析 JSON 大纲
            import re

            json_match = re.search(r'\{[^{}]*"outline"\s*:\s*\[([^\]]*)\][^{}]*\}', answer)
            if json_match:
                items = re.findall(r'"([^"]+)"', json_match.group(1))
                if items:
                    return items
        except Exception as e:
            logger.debug(f"大纲生成失败: {e}")
        return []

    def _write_cache(self, ctx):
        """写入 L1/L2 缓存 — PRD §10.6 / §4.4"""
        if industrial_enabled():
            return
        try:
            # Image-dependent, experimental, degraded and injection-affected answers are not shared text-cache entries.
            if (
                ctx.image_path
                or ctx.ab_experiment
                or ctx.degraded
                or ctx.ce_stage_provenance == "deterministic_fallback"
                or getattr(ctx, "injection_refused", False)
                or getattr(ctx, "injection_quarantined_doc_ids", None)
                or getattr(ctx, "injection_downweighted_doc_ids", None)
                or getattr(ctx, "injection_flagged_doc_ids", None)
            ):
                return
            if (
                ctx.rewrite_result is None
                or ctx.rewrite_result.fallback
                or ctx.rewrite_result.business_type == "regulation"
            ):
                return
            cache_key = self._build_cache_key(ctx)
            requires_ctx = ctx.rewrite_result.requires_context if ctx.rewrite_result else False
            # PRD §10.6: 上下文依赖型查询的缓存仅限同一 session
            if requires_ctx:
                if not ctx.session_id or not ctx.user_id:
                    return
                cache_key = self._scope_cache_key_to_session(
                    cache_key, ctx.session_id, ctx.user_id, access_scope=self._session_access_scope(ctx)
                )
            cache_value = {
                "answer": ctx.final_response,
                "doc_ids": ctx.evidence_locked_doc_ids,
                "business_type": ctx.rewrite_result.business_type if ctx.rewrite_result else "general",
            }
            self.cache.set(cache_key, cache_value, ctx.user_role_mask, ctx.user_dept_mask)
        except Exception as e:
            logger.warning(f"缓存写入失败: {e}")
