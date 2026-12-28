"""Graph capability gate and degradation/cache propagation contracts.

These cover the S-01 and S-02 blockers found by the PR #189 review:

* S-01: a graph route/retrieval failure must mark the request degraded and
  therefore bypass shared answer-cache writes; a degraded graph retrieval
  result must be reported through ``on_degradation`` as
  ``graph_retrieval``.
* S-02: ``common.release_contract.graph_capability_enabled()`` is the single
  runtime gate for the graph path, enforced by both the pipeline and the
  recall manager (and thus the retrieval service which calls the manager).
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np

import core.pipeline as pipeline_module
import retrieval.parallel_recall as parallel_recall_module
from core.pipeline import OnlineRAGPipeline
from core.pipeline_context import QueryRewriteResult, RequestContext
from knowledge_graph.models import GraphRetrievalResult
from knowledge_graph.routing import GraphQueryType, RouteDecision
from retrieval.parallel_recall import ParallelRecallManager


def _rewrite() -> QueryRewriteResult:
    return QueryRewriteResult(
        rewritten_query="烟酰胺 法规",
        business_type="general",
        intent="general",
        requires_context=False,
        confidence=0.9,
        fallback=False,
    )


def _ctx() -> RequestContext:
    ctx = RequestContext(user_input="烟酰胺的限量是多少", user_id="u1")
    ctx.rewrite_result = _rewrite()
    return ctx


class _Retriever:
    def __init__(self, *, decision=None, error: Exception | None = None, result=None):
        self._decision = decision
        self._error = error
        self._result = result
        self.route_calls: list[str] = []
        self.retrieve_calls: list[object] = []

    def route(self, query: str) -> RouteDecision:
        self.route_calls.append(query)
        if self._error is not None:
            raise self._error
        return self._decision

    def retrieve(self, request) -> GraphRetrievalResult:
        self.retrieve_calls.append(request)
        return self._result


def _pipeline_with_retriever(retriever) -> OnlineRAGPipeline:
    pipeline = OnlineRAGPipeline.__new__(OnlineRAGPipeline)
    pipeline._parallel_recall = SimpleNamespace(graph_retriever=retriever)
    pipeline._cache = MagicMock()
    return pipeline


def _manager_with_retriever(retriever) -> ParallelRecallManager:
    manager = ParallelRecallManager.__new__(ParallelRecallManager)
    manager._dense_retriever = None
    manager._bm25_retriever = None
    manager._clip_retriever = None
    manager._rewrite_variants_retriever = None
    manager._graph_retriever = retriever
    manager.max_workers = 2
    manager._recall_es_fallback = lambda *args, **kwargs: []
    return manager


def _execute_graph(manager, *, on_degradation=None):
    return manager.execute(
        query="烟酰胺 法规",
        query_embedding=np.array([0.1, 0.2]),
        user_role_mask=0,
        user_dept_mask=0,
        use_clip=False,
        clip_top_k=0,
        top_k_per_path={"graph_retrieval": {"enabled": True, "top_k": 10}},
        on_degradation=on_degradation,
    )


# ── S-01a: route degradation and exceptions ────────────────────────────────


def test_decide_graph_path_marks_request_degraded_on_degraded_route(monkeypatch):
    monkeypatch.setitem(pipeline_module.config, "graph", {"enabled": True})
    monkeypatch.delenv("RAG_RELEASE_PROFILE", raising=False)
    retriever = _Retriever(
        decision=RouteDecision(
            GraphQueryType.NONE,
            ("graph store unavailable: GraphStoreError",),
            (),
            degraded=True,
            degraded_reason="graph_store_error:GraphStoreError",
        )
    )
    pipeline = _pipeline_with_retriever(retriever)
    ctx = _ctx()

    assert pipeline._decide_graph_path(ctx) is None
    assert ctx.degraded is True
    assert "graph" in (ctx.fallback_reason or "").lower()


def test_decide_graph_path_marks_request_degraded_on_route_exception(monkeypatch):
    monkeypatch.setitem(pipeline_module.config, "graph", {"enabled": True})
    monkeypatch.delenv("RAG_RELEASE_PROFILE", raising=False)
    retriever = _Retriever(error=TimeoutError("graph store timed out"))
    pipeline = _pipeline_with_retriever(retriever)
    ctx = _ctx()

    assert pipeline._decide_graph_path(ctx) is None
    assert ctx.degraded is True
    assert "graph" in (ctx.fallback_reason or "").lower()


def test_graph_route_degradation_skips_cache_write(monkeypatch):
    monkeypatch.setitem(pipeline_module.config, "graph", {"enabled": True})
    monkeypatch.delenv("RAG_RELEASE_PROFILE", raising=False)
    retriever = _Retriever(error=TimeoutError("graph store timed out"))
    pipeline = _pipeline_with_retriever(retriever)
    ctx = _ctx()
    ctx.final_response = "answer"
    ctx.evidence_locked_doc_ids = ["doc-ok"]

    assert pipeline._decide_graph_path(ctx) is None
    pipeline._write_cache(ctx)

    pipeline._cache.set.assert_not_called()


# ── S-01b: degraded graph retrieval result ──────────────────────────────────


def test_degraded_graph_result_triggers_on_degradation(monkeypatch):
    monkeypatch.setitem(parallel_recall_module.config, "graph", {"enabled": True})
    monkeypatch.delenv("RAG_RELEASE_PROFILE", raising=False)
    retriever = _Retriever(
        result=GraphRetrievalResult(
            degraded=True,
            degraded_reason="graph_store_error:TimeoutError",
        )
    )
    manager = _manager_with_retriever(retriever)
    degraded: list[tuple[str, ...]] = []

    outcome = _execute_graph(manager, on_degradation=lambda paths: degraded.append(paths))

    assert outcome.graph_result is not None
    assert outcome.graph_result.degraded is True
    assert any("graph_retrieval" in paths for paths in degraded)


@patch("core.pipeline.log_audit_event")
def test_pipeline_marks_request_degraded_when_graph_result_is_degraded(_mock_audit, monkeypatch):
    from retrieval.parallel_recall import ParallelRecallOutcome
    from tests.test_pipeline_ordering import _setup_pipeline_mocks

    pipeline = OnlineRAGPipeline()
    _setup_pipeline_mocks(pipeline)
    pipeline._complexity_evaluator = MagicMock()
    pipeline._complexity_evaluator.evaluate.return_value = False
    pipeline._should_use_clip_sync = lambda _rewrite: (False, 0)
    pipeline._parallel_recall.execute.return_value = ParallelRecallOutcome(
        results=[],
        agreement_score=0.0,
        graph_result=GraphRetrievalResult(
            degraded=True,
            degraded_reason="graph_store_error:TimeoutError",
        ),
    )
    ctx = _ctx()

    pipeline.process(ctx)

    assert ctx.degraded is True
    pipeline._cache.set.assert_not_called()


# ── S-02a/b: manager enforces the canonical gate ────────────────────────────


def test_manager_does_not_submit_graph_when_config_graph_is_disabled(monkeypatch):
    monkeypatch.setitem(parallel_recall_module.config, "graph", {"enabled": False})
    monkeypatch.delenv("RAG_RELEASE_PROFILE", raising=False)
    retriever = _Retriever(result=GraphRetrievalResult())
    manager = _manager_with_retriever(retriever)

    outcome = _execute_graph(manager)

    assert retriever.retrieve_calls == []
    assert outcome.graph_result is None


def test_manager_does_not_submit_graph_under_industrial_profile(monkeypatch):
    import common.release_contract as release_contract

    monkeypatch.setitem(parallel_recall_module.config, "graph", {"enabled": True})
    monkeypatch.setenv("RAG_RELEASE_PROFILE", "industrial")
    monkeypatch.setattr(release_contract, "current_manifest", lambda epoch: None)
    retriever = _Retriever(result=GraphRetrievalResult())
    manager = _manager_with_retriever(retriever)

    outcome = _execute_graph(manager)

    assert retriever.retrieve_calls == []
    assert outcome.graph_result is None


# ── S-02c: pipeline delegates to graph_capability_enabled ──────────────────


def test_decide_graph_path_delegates_to_graph_capability_enabled(monkeypatch):
    monkeypatch.setitem(pipeline_module.config, "graph", {"enabled": True})
    monkeypatch.delenv("RAG_RELEASE_PROFILE", raising=False)
    seen: list[object] = []
    monkeypatch.setattr(
        pipeline_module,
        "graph_capability_enabled",
        lambda cfg: seen.append(cfg) or False,
        raising=False,
    )
    retriever = _Retriever(
        decision=RouteDecision(GraphQueryType.ENTITY_RELATION, ("entity linked",), ("ingredient:x",))
    )
    pipeline = _pipeline_with_retriever(retriever)
    ctx = _ctx()

    assert pipeline._decide_graph_path(ctx) is None
    assert seen and seen[0] is pipeline_module.config
    assert retriever.route_calls == []


def test_decide_graph_path_skips_graph_when_config_disabled(monkeypatch):
    monkeypatch.setitem(pipeline_module.config, "graph", {"enabled": False})
    monkeypatch.delenv("RAG_RELEASE_PROFILE", raising=False)
    retriever = _Retriever(
        decision=RouteDecision(GraphQueryType.ENTITY_RELATION, ("entity linked",), ("ingredient:x",))
    )
    pipeline = _pipeline_with_retriever(retriever)
    ctx = _ctx()

    assert pipeline._decide_graph_path(ctx) is None
    assert retriever.route_calls == []


def test_decide_graph_path_skips_graph_for_industrial_profile(monkeypatch):
    monkeypatch.setitem(pipeline_module.config, "graph", {"enabled": True})
    monkeypatch.setenv("RAG_RELEASE_PROFILE", "industrial")
    retriever = _Retriever(
        decision=RouteDecision(GraphQueryType.ENTITY_RELATION, ("entity linked",), ("ingredient:x",))
    )
    pipeline = _pipeline_with_retriever(retriever)
    ctx = _ctx()

    assert pipeline._decide_graph_path(ctx) is None
    assert retriever.route_calls == []
