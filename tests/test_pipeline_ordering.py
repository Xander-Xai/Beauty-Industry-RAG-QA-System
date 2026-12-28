"""
GAP-15: 核心管线变量排序修复测试

验证：
1) is_complex 在使用前已赋值（无 NameError）
2) 复杂度评估失败时降级为简单模型
"""

import os
import sys
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.pipeline import OnlineRAGPipeline
from core.pipeline_context import (
    AnswerGateResult,
    EvidenceGateResult,
    GenerationResult,
    QueryRewriteResult,
    RequestContext,
)

# ── helpers ──────────────────────────────────────────────────


def _make_ctx(user_input: str = "烟酰胺的安全性") -> RequestContext:
    """构造最小 RequestContext（request_id / user_id 自动填充）"""
    return RequestContext(user_input=user_input, user_id="test_user")


def _make_rewrite(**overrides) -> QueryRewriteResult:
    defaults = dict(
        rewritten_query="烟酰胺 安全性",
        business_type="general",
        intent="general",
        requires_context=False,
        confidence=0.9,
        fallback=False,
    )
    defaults.update(overrides)
    return QueryRewriteResult(**defaults)


def _setup_pipeline_mocks(pipeline: MagicMock, rewrite: QueryRewriteResult | None = None):
    """为 pipeline 的懒加载子模块统一注入 mock 行为。

    仅设置通过 process() 主路径所需的行为；
    各测试可在此基础上按需调整。
    """
    if rewrite is None:
        rewrite = _make_rewrite()

    # A/B 分流 —— 无运行实验
    pipeline._ab_platform = MagicMock()
    pipeline._ab_platform.get_running_experiments.return_value = []

    # Query Rewrite
    pipeline._query_rewriter = MagicMock()
    pipeline._query_rewriter.rewrite.return_value = rewrite

    # 缓存 —— 默认 MISS
    pipeline._cache = MagicMock()
    pipeline._cache.get.return_value = None
    pipeline._cache.set.return_value = None

    # KV 准入 —— 默认通过
    pipeline._admission = MagicMock()
    pipeline._admission.admit.return_value = (True, "ok", "P1")
    pipeline._admission.get_pressure.return_value = 0.5
    pipeline._admission.get_effective_max_tokens.return_value = 512
    pipeline._admission.get_truncation_tokens.return_value = None
    pipeline._admission.should_force_downgrade.return_value = False

    # Embedding / Recall / Rerank / Evidence / LLM / AnswerGate
    pipeline._embedding_service = MagicMock()
    pipeline._embedding_service.encode_text.return_value = [0.1] * 768

    pipeline._parallel_recall = MagicMock()
    from retrieval.parallel_recall import ParallelRecallOutcome

    pipeline._parallel_recall.execute.return_value = ParallelRecallOutcome(
        results=[],
        agreement_score=0.0,
        graph_result=None,
    )

    pipeline._bi_encoder = MagicMock()
    pipeline._bi_encoder.rerank.return_value = []

    pipeline._cross_encoder_ensemble = MagicMock()
    pipeline._cross_encoder_ensemble.rerank.return_value = []

    pipeline._evidence_gate = MagicMock()
    pipeline._evidence_gate.evaluate.return_value = EvidenceGateResult(
        evidence_score=0.8,
        ce_top1_score=0.9,
        ce_top3_mean_score=0.85,
        retrieval_agreement_score=0.7,
        doc_consistency_score=0.8,
        decision="pass",
        top_docs=[],
    )

    pipeline._llm_client = MagicMock()
    pipeline._llm_client.generate.return_value = GenerationResult(
        answer="烟酰胺在推荐浓度下是安全的。",
        model_used="qwen3-4b",
        max_tokens=512,
        has_more=False,
    )

    pipeline._answer_gate = MagicMock()
    pipeline._answer_gate.verify.return_value = AnswerGateResult(
        nli_contradiction_score=0.0,
        nli_entailment_score=0.95,
        passed=True,
    )


# ── tests ────────────────────────────────────────────────────


class TestPipelineVariableOrdering:
    """GAP-15: 确保 is_complex 在使用前已赋值且异常路径安全。"""

    @patch("core.pipeline.log_audit_event")
    def test_normal_path_no_name_error(self, _mock_audit):
        """复杂度评估正常完成，target_model 按 is_complex 选择，无 NameError。"""
        pipeline = OnlineRAGPipeline()
        _setup_pipeline_mocks(pipeline)
        pipeline._complexity_evaluator = MagicMock()
        pipeline._complexity_evaluator.evaluate.return_value = True  # 复杂查询

        ctx = _make_ctx()
        pipeline.process(ctx)

        # 复杂查询 → complex tier
        gen = pipeline._llm_client.generate
        assert gen.call_count == 1
        assert gen.call_args.kwargs.get("target_model") == "complex"
        assert ctx.degraded is False
        assert "complexity_eval_fallback" not in (ctx.fallback_reason or "")

    @patch("core.pipeline.log_audit_event")
    def test_complexity_failure_degrades_to_simple_model(self, _mock_audit):
        """复杂度评估器抛异常 → 降级为 4B，ctx.degraded=True。"""
        pipeline = OnlineRAGPipeline()
        _setup_pipeline_mocks(pipeline)
        # 模拟复杂度评估失败
        pipeline._complexity_evaluator = MagicMock()
        pipeline._complexity_evaluator.evaluate.side_effect = RuntimeError("BERT model load failed")

        ctx = _make_ctx()
        pipeline.process(ctx)

        gen = pipeline._llm_client.generate
        assert gen.call_count == 1
        assert gen.call_args.kwargs.get("target_model") == "simple"
        assert ctx.degraded is True
        assert "complexity_eval_fallback" in ctx.fallback_reason
        assert "BERT model load failed" in ctx.fallback_reason

    @patch("core.pipeline.log_audit_event")
    def test_explicit_ce_fallback_cannot_be_used_as_generation_evidence(self, _mock_audit):
        from retrieval.evidence_gate import EvidenceEnsembleGate

        pipeline = OnlineRAGPipeline()
        _setup_pipeline_mocks(pipeline)
        pipeline._complexity_evaluator = MagicMock()
        pipeline._complexity_evaluator.evaluate.return_value = False
        ctx = _make_ctx()

        def degraded_rerank(**kwargs):
            kwargs["ctx"].ce_stage_provenance = "deterministic_fallback"
            return [MagicMock(ce_score_ensemble=0.99)]

        pipeline._cross_encoder_ensemble.rerank.side_effect = degraded_rerank
        gate = EvidenceEnsembleGate()
        pipeline._evidence_gate.evaluate.side_effect = gate.evaluate
        pipeline.process(ctx)
        assert pipeline._evidence_gate.evaluate.call_args.kwargs["rerank_results"] == []
        assert ctx.evidence_result.decision == "reject"
        pipeline._llm_client.generate.assert_not_called()


@pytest.mark.parametrize(
    ("failure_kind", "expected_path", "dense_count"),
    [
        ("bm25", "bm25_es", 50),
        ("rrf", "rrf_fusion", 50),
        ("fallback", "bm25_fallback", 1),
    ],
)
@patch("core.pipeline.log_audit_event")
def test_partial_recall_failure_marks_response_degraded_and_skips_cache(
    _mock_audit, monkeypatch, failure_kind, expected_path, dense_count
):
    """A successful answer from only some recall paths is not a cacheable healthy run."""
    from common.models import RecallResult
    from retrieval.parallel_recall import ParallelRecallManager

    pipeline = OnlineRAGPipeline()
    _setup_pipeline_mocks(pipeline)
    pipeline._complexity_evaluator = MagicMock()
    pipeline._complexity_evaluator.evaluate.return_value = False
    pipeline._should_use_clip_sync = lambda _rewrite: (False, 0)

    recall = ParallelRecallManager.__new__(ParallelRecallManager)
    recall.max_workers = 2
    recall._recall_dense = lambda *_args: [
        RecallResult(
            doc_id=f"doc-{index}",
            content="evidence",
            score=1.0,
            source="dense_bge",
            metadata={"role_mask": 0, "dept_mask": 0},
        )
        for index in range(dense_count)
    ]

    if failure_kind == "bm25":

        def _bm25_failure(*_args):
            raise RuntimeError("elasticsearch unavailable")

        recall._recall_bm25 = _bm25_failure
        recall._recall_es_fallback = lambda *_args, **_kwargs: []
    elif failure_kind == "rrf":
        recall._recall_bm25 = lambda *_args: []
        recall._recall_es_fallback = lambda *_args, **_kwargs: []

        def _rrf_failure(*_args, **_kwargs):
            raise RuntimeError("fusion unavailable")

        monkeypatch.setattr("retrieval.parallel_recall.rrf_fusion", _rrf_failure)
    else:
        recall._recall_bm25 = lambda *_args: []

        def _fallback_failure(*_args, **_kwargs):
            raise RuntimeError("fallback unavailable")

        recall._recall_es_fallback = _fallback_failure
    pipeline._parallel_recall = recall

    ctx = _make_ctx()
    assert pipeline.process(ctx) == "烟酰胺在推荐浓度下是安全的。"

    pipeline._cache.set.assert_not_called()
    assert ctx.degraded is True
    assert expected_path in (ctx.fallback_reason or "")


@pytest.mark.parametrize(
    ("field_name", "value"),
    [
        ("injection_quarantined_doc_ids", ["doc-quarantined"]),
        ("injection_downweighted_doc_ids", ["doc-downweighted"]),
        ("injection_flagged_doc_ids", ["doc-flagged"]),
        ("injection_refused", True),
    ],
)
def test_write_cache_skips_any_injection_scan_action(field_name, value):
    pipeline = OnlineRAGPipeline.__new__(OnlineRAGPipeline)
    pipeline._cache = MagicMock()
    ctx = _make_ctx()
    ctx.rewrite_result = _make_rewrite()
    ctx.final_response = "answer"
    ctx.evidence_locked_doc_ids = ["doc-ok"]
    setattr(ctx, field_name, value)

    pipeline._write_cache(ctx)

    pipeline._cache.set.assert_not_called()


def test_write_cache_still_writes_for_clean_request():
    pipeline = OnlineRAGPipeline.__new__(OnlineRAGPipeline)
    pipeline._cache = MagicMock()
    ctx = _make_ctx()
    ctx.rewrite_result = _make_rewrite()
    ctx.final_response = "answer"
    ctx.evidence_locked_doc_ids = ["doc-ok"]

    pipeline._write_cache(ctx)

    pipeline._cache.set.assert_called_once()


# ── Ticket 06: _generate_outline uses LLMClient helper and route_chat content ──


@pytest.mark.parametrize(
    ("router_result", "expected"),
    [
        ({"content": '{"outline": ["适用范围", "使用限量"]}', "prefix_cache_hit": False}, ["适用范围", "使用限量"]),
        ('{"outline": ["适用范围", "使用限量"]}', ["适用范围", "使用限量"]),
    ],
    ids=["dict-content", "string-content"],
)
def test_generate_outline_uses_llm_client_helper_and_extracts_content(router_result, expected):
    pipeline = OnlineRAGPipeline.__new__(OnlineRAGPipeline)
    llm = MagicMock()
    llm._build_messages.return_value = [{"role": "system", "content": "prompt"}]
    llm._resolve_endpoint.return_value = "gen_4b"
    llm.router.route_chat.return_value = router_result
    pipeline._llm_client = llm

    ctx = _make_ctx()
    outline = pipeline._generate_outline(ctx, "simple")

    assert outline == expected
    llm._build_messages.assert_called_once_with(ctx)
    assert llm.router.route_chat.call_args.kwargs["messages"][0] == {"role": "system", "content": "prompt"}
