"""Request-level isolation of the graph retrieval path.

The defect this file guards against is a *shared-state* defect, not a logic
defect. ``OnlineRAGPipeline`` is a process-wide singleton
(``api/routes.py`` keeps one ``_pipeline``) and ``ParallelRecallManager`` is
its lazy singleton, so the manager instance is shared by every request that the
process serves — including concurrent ones.

The graph path used to publish its typed payload by writing it to an instance
attribute (``ParallelRecallManager._last_graph_result``) and the pipeline read
that attribute back. Two consequences follow, and both are permission
failures, not cosmetic ones:

1. **Sequential leak.** Request A is a graph question under a permissive
   role mask. Request B is an ordinary question that never enables the graph
   path. B reads A's payload out of the shared attribute and carries A's
   graph facts — including facts B is not authorised to see.
2. **Concurrent cross-talk.** Two requests overlap; whichever wrote the
   attribute last wins, and the other request's facts are attributed to the
   wrong identity.

The contract this file pins down is therefore: *the typed graph payload of a
request is reachable only through the return value of that request's
``execute()`` call, and only when that request actually ran the graph path.*

Everything here is offline: the graph retriever is a local double that returns
facts tagged with the caller's own role/dept masks, so a leak is observable
without a database.
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest

import retrieval.parallel_recall as parallel_recall_module
from core.pipeline_context import RecallResult
from knowledge_graph.models import GraphFact, GraphRetrievalResult
from retrieval.parallel_recall import ParallelRecallManager

#: Two disjoint identities. Neither mask is a superset of the other, so a
#: leak between them is a real authorisation failure rather than a cosmetic
#: difference.
ALICE_ROLE, ALICE_DEPT = 0b0001, 0b0001
BOB_ROLE, BOB_DEPT = 0b0010, 0b0100

ALICE_FACT_ID = "fact-for-alice"
BOB_FACT_ID = "fact-for-bob"


@pytest.fixture(autouse=True)
def _enable_graph_capability(monkeypatch):
    """These isolation tests exercise the graph path directly, so open its runtime gate."""
    monkeypatch.delenv("RAG_RELEASE_PROFILE", raising=False)
    monkeypatch.setitem(
        parallel_recall_module.config,
        "graph",
        {**parallel_recall_module.config.get("graph", {}), "enabled": True},
    )


def _fact(fact_id: str, chunk_id: str, label: str) -> GraphFact:
    return GraphFact(
        fact_id=fact_id,
        subject_id=f"ingredient:{fact_id}",
        subject_type="Ingredient",
        subject_label=label,
        predicate="REGULATED_BY",
        object_id=f"regulation:{fact_id}",
        object_type="Regulation",
        object_label=f"{label}法规",
        path=("REGULATED_BY",),
        hop_count=1,
        evidence_chunk_ids=(chunk_id,),
        evidence_doc_ids=(f"doc-{fact_id}",),
        provenance={"source_ids": [f"source-{fact_id}"], "content_hashes": []},
        confidence=1,
    )


class _FakeGraphRetriever:
    """A graph retriever that answers per identity, with a per-call barrier.

    ``retrieve`` returns facts that are *tagged with the caller's own*
    authorisation, exactly as the real retriever does after its second
    authorisation check. A payload that belongs to a different identity is
    therefore visible as a wrong fact id.
    """

    def __init__(
        self,
        *,
        gate: threading.Event | None = None,
        barrier: threading.Barrier | None = None,
        delay: float = 0.0,
    ):
        self._gate = gate
        self._barrier = barrier
        self._delay = delay
        self.calls: list[tuple[str, int, int]] = []
        self._lock = threading.Lock()
        self._in_flight = 0
        self.max_in_flight = 0

    def retrieve(self, request) -> GraphRetrievalResult:
        with self._lock:
            self.calls.append((request.query, request.user_role_mask, request.user_dept_mask))
            self._in_flight += 1
            self.max_in_flight = max(self.max_in_flight, self._in_flight)
        try:
            if self._barrier is not None:
                # Deterministically prove that both identities are inside
                # retrieve() at the same time.
                self._barrier.wait(timeout=10)
            if self._gate is not None:
                # Hold the request inside the graph path so a second request
                # genuinely overlaps it.
                self._gate.wait(timeout=5)
            if self._delay:
                import time

                time.sleep(self._delay)

            role = request.user_role_mask
            if role == ALICE_ROLE:
                facts = [_fact(ALICE_FACT_ID, "chunk-alice", "Alice成分")]
            elif role == BOB_ROLE:
                facts = [_fact(BOB_FACT_ID, "chunk-bob", "Bob成分")]
            else:
                facts = []
            return GraphRetrievalResult(
                facts=facts,
                entity_ids=[f.subject_id for f in facts],
                path_count=len(facts),
                completeness="COMPLETE",
                doc_version_epoch=request.epoch,
            )
        finally:
            with self._lock:
                self._in_flight -= 1


class _ExplodingGraphRetriever:
    """A graph retriever that fails after a successful call."""

    def __init__(self, *, fail_after_first: bool = True):
        self._calls = 0
        self._fail_after_first = fail_after_first

    def retrieve(self, request) -> GraphRetrievalResult:
        self._calls += 1
        if self._calls == 1:
            return GraphRetrievalResult(
                facts=[_fact(ALICE_FACT_ID, "chunk-alice", "Alice成分")],
                completeness="COMPLETE",
                doc_version_epoch=request.epoch,
            )
        if self._fail_after_first:
            raise TimeoutError("graph store did not answer within the budget")
        return GraphRetrievalResult(completeness="COMPLETE", doc_version_epoch=request.epoch)


def _manager(retriever) -> ParallelRecallManager:
    """A manager with every path but the graph path stubbed out."""
    manager = ParallelRecallManager.__new__(ParallelRecallManager)
    manager._dense_retriever = None
    manager._bm25_retriever = None
    manager._clip_retriever = None
    manager._rewrite_variants_retriever = None
    manager._graph_retriever = retriever
    manager.max_workers = 4
    # The supplementary ES fallback would otherwise reach for a live cluster
    # when the fused set is small. It is not what this file is about.
    manager._recall_es_fallback = lambda *args, **kwargs: []
    return manager


def _graph_only_top_k() -> dict:
    return {"graph_retrieval": {"enabled": True, "top_k": 10}}


def _no_graph_top_k() -> dict:
    return {"graph_retrieval": {"enabled": False, "top_k": 10}}


def _execute(manager, *, role: int, dept: int, top_k: dict, query: str = "问题"):
    return manager.execute(
        query=query,
        query_embedding=np.array([0.1, 0.2]),
        user_role_mask=role,
        user_dept_mask=dept,
        use_clip=False,
        clip_top_k=0,
        top_k_per_path=top_k,
    )


# ── 1. the shared attribute is gone ────────────────────────────────────────


def test_manager_exposes_no_request_level_graph_attribute():
    """No instance attribute may hold a request's business result.

    This is the structural guard: a future change that reintroduces a
    ``self._last_*`` style attribute fails here rather than in production.
    It inspects a normally initialized manager before and after a graph query.
    """
    manager = ParallelRecallManager()
    try:
        manager._graph_retriever = _FakeGraphRetriever()
        manager._recall_es_fallback = lambda *args, **kwargs: []

        def forbidden_graph_state() -> list[str]:
            return [name for name in vars(manager) if "graph_result" in name or "last_graph" in name]

        assert forbidden_graph_state() == [], "request-level graph state on the shared manager"

        outcome = _execute(manager, role=ALICE_ROLE, dept=ALICE_DEPT, top_k=_graph_only_top_k())

        assert outcome.graph_result is not None
        assert forbidden_graph_state() == [], "request-level graph state on the shared manager"
        assert all(value is not outcome.graph_result for value in vars(manager).values())
        assert all(ALICE_FACT_ID not in repr(value) for value in vars(manager).values())
    finally:
        manager._clip_pool.shutdown(wait=False)


def test_execute_returns_the_graph_payload_it_produced():
    """The payload is reachable through the return value of the same call."""
    manager = _manager(_FakeGraphRetriever())
    outcome = _execute(manager, role=ALICE_ROLE, dept=ALICE_DEPT, top_k=_graph_only_top_k())

    assert outcome.graph_result is not None
    assert [fact.fact_id for fact in outcome.graph_result.facts] == [ALICE_FACT_ID]
    assert outcome.graph_result.entity_ids == [f"ingredient:{ALICE_FACT_ID}"]


# ── 2. two identities, concurrently ───────────────────────────────────────


def test_two_identities_running_graph_retrieval_concurrently_do_not_see_each_other():
    """Concurrent graph requests must not exchange their typed payload."""
    barrier = threading.Barrier(2, timeout=10)
    retriever = _FakeGraphRetriever(barrier=barrier)
    manager = _manager(retriever)

    started = threading.Barrier(2, timeout=10)

    def run(role: int, dept: int):
        started.wait()
        return _execute(manager, role=role, dept=dept, top_k=_graph_only_top_k())

    with ThreadPoolExecutor(max_workers=2) as pool:
        alice_future = pool.submit(run, ALICE_ROLE, ALICE_DEPT)
        bob_future = pool.submit(run, BOB_ROLE, BOB_DEPT)
        alice = alice_future.result(timeout=15)
        bob = bob_future.result(timeout=15)

    assert retriever.max_in_flight == 2, "the two graph retrievals did not actually overlap"
    assert {call[1:] for call in retriever.calls} == {
        (ALICE_ROLE, ALICE_DEPT),
        (BOB_ROLE, BOB_DEPT),
    }
    assert alice.graph_result is not None and bob.graph_result is not None
    assert alice.graph_result is not bob.graph_result, "the two requests shared one payload object"
    assert [f.fact_id for f in alice.graph_result.facts] == [ALICE_FACT_ID]
    assert [f.fact_id for f in bob.graph_result.facts] == [BOB_FACT_ID]
    assert alice.graph_result.doc_version_epoch == bob.graph_result.doc_version_epoch


def test_concurrent_graph_requests_keep_their_flat_projection_separate():
    """The flat recall list must match the payload of the same request."""
    gate = threading.Event()
    manager = _manager(_FakeGraphRetriever(gate=gate))

    def run(role: int, dept: int):
        return _execute(manager, role=role, dept=dept, top_k=_graph_only_top_k())

    with ThreadPoolExecutor(max_workers=2) as pool:
        alice_future = pool.submit(run, ALICE_ROLE, ALICE_DEPT)
        bob_future = pool.submit(run, BOB_ROLE, BOB_DEPT)
        alice = alice_future.result(timeout=15)
        bob = bob_future.result(timeout=15)

    alice_docs = {r.doc_id for r in alice.results}
    bob_docs = {r.doc_id for r in bob.results}
    assert alice_docs == {"chunk-alice"}
    assert bob_docs == {"chunk-bob"}


# ── 3. an ordinary question after a graph question ─────────────────────────


def test_ordinary_question_after_a_graph_question_gets_no_graph_payload():
    """A non-graph request must not inherit the previous request's payload."""
    manager = _manager(_FakeGraphRetriever())

    graph_outcome = _execute(manager, role=ALICE_ROLE, dept=ALICE_DEPT, top_k=_graph_only_top_k())
    assert graph_outcome.graph_result is not None

    plain_outcome = _execute(manager, role=BOB_ROLE, dept=BOB_DEPT, top_k=_no_graph_top_k())

    assert plain_outcome.graph_result is None
    assert plain_outcome.results == []


def test_graph_switched_off_after_a_graph_question_leaves_no_residue():
    """Turning the path off must leave nothing behind for the next request."""
    manager = _manager(_FakeGraphRetriever())

    _execute(manager, role=ALICE_ROLE, dept=ALICE_DEPT, top_k=_graph_only_top_k())
    off_outcome = _execute(manager, role=ALICE_ROLE, dept=ALICE_DEPT, top_k=_no_graph_top_k())

    assert off_outcome.graph_result is None
    assert off_outcome.results == []


# ── 4. failure after a successful graph request ───────────────────────────


def test_timeout_after_a_successful_graph_request_does_not_leak_the_earlier_payload():
    """A failing graph request must report no payload, not the previous one."""
    manager = _manager(_ExplodingGraphRetriever())

    first = _execute(manager, role=ALICE_ROLE, dept=ALICE_DEPT, top_k=_graph_only_top_k())
    assert first.graph_result is not None

    degraded: list[tuple[str, ...]] = []
    manager.execute(
        query="问题",
        query_embedding=np.array([0.1, 0.2]),
        user_role_mask=ALICE_ROLE,
        user_dept_mask=ALICE_DEPT,
        use_clip=False,
        clip_top_k=0,
        top_k_per_path=_graph_only_top_k(),
        on_degradation=degraded.extend,
    )

    second = _execute(manager, role=ALICE_ROLE, dept=ALICE_DEPT, top_k=_graph_only_top_k())
    assert second.graph_result is None, "a timed-out graph request must not resurrect an earlier payload"


def test_exception_after_a_successful_graph_request_does_not_leak_the_earlier_payload():
    """An exception in the graph path must not resurrect an earlier payload."""
    manager = _manager(_ExplodingGraphRetriever())

    first = _execute(manager, role=ALICE_ROLE, dept=ALICE_DEPT, top_k=_graph_only_top_k())
    assert first.graph_result is not None

    # The second call raises inside the graph path; execute() records it as a
    # failed path and must not publish a payload.
    outcome = _execute(manager, role=ALICE_ROLE, dept=ALICE_DEPT, top_k=_graph_only_top_k())
    assert outcome.graph_result is None


def test_graph_path_failure_is_reported_as_a_degradation():
    """A failed graph path is a degradation, and it says so."""
    manager = _manager(_ExplodingGraphRetriever())
    _execute(manager, role=ALICE_ROLE, dept=ALICE_DEPT, top_k=_graph_only_top_k())

    degraded: list[tuple[str, ...]] = []
    manager.execute(
        query="问题",
        query_embedding=np.array([0.1, 0.2]),
        user_role_mask=ALICE_ROLE,
        user_dept_mask=ALICE_DEPT,
        use_clip=False,
        clip_top_k=0,
        top_k_per_path=_graph_only_top_k(),
        on_degradation=lambda paths: degraded.append(paths),
    )
    assert any("graph_retrieval" in paths for paths in degraded)


# ── 5. the pipeline publishes only the payload of its own request ──────────


def test_pipeline_publishes_only_the_graph_payload_of_its_own_request(monkeypatch):
    """The pipeline must not read a graph payload from the manager's state."""
    from core.pipeline import OnlineRAGPipeline
    from core.pipeline_context import RequestContext
    from retrieval.parallel_recall import ParallelRecallOutcome
    from tests.test_pipeline_ordering import _setup_pipeline_mocks

    pipeline = OnlineRAGPipeline()
    _setup_pipeline_mocks(pipeline)

    payload = GraphRetrievalResult(
        facts=[_fact(ALICE_FACT_ID, "chunk-alice", "Alice成分")],
        completeness="COMPLETE",
    )
    pipeline._parallel_recall.execute.return_value = ParallelRecallOutcome(
        results=[RecallResult(doc_id="chunk-alice", content="c", score=1.0, source="graph_retrieval")],
        agreement_score=1.0,
        graph_result=payload,
    )

    # A poisoned shared attribute must not be consulted.
    pipeline._parallel_recall._last_graph_result = "poisoned"

    ctx = RequestContext(user_input="问题", user_id="u1")
    from unittest.mock import patch

    with patch("core.pipeline.log_audit_event"):
        pipeline.process(ctx)

    assert ctx.graph_result is payload


def test_pipeline_leaves_graph_result_empty_when_the_path_did_not_run(monkeypatch):
    """A request that never enabled the graph path carries no payload."""
    from core.pipeline import OnlineRAGPipeline
    from core.pipeline_context import RequestContext
    from retrieval.parallel_recall import ParallelRecallOutcome
    from tests.test_pipeline_ordering import _setup_pipeline_mocks

    pipeline = OnlineRAGPipeline()
    _setup_pipeline_mocks(pipeline)
    pipeline._parallel_recall.execute.return_value = ParallelRecallOutcome(
        results=[],
        agreement_score=0.0,
        graph_result=None,
    )
    pipeline._parallel_recall._last_graph_result = GraphRetrievalResult(
        facts=[_fact(ALICE_FACT_ID, "chunk-alice", "Alice成分")]
    )

    ctx = RequestContext(user_input="普通问题", user_id="u2")
    from unittest.mock import patch

    with patch("core.pipeline.log_audit_event"):
        pipeline.process(ctx)

    assert ctx.graph_result is None


# ── 6. async isolation ─────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_async_concurrent_graph_requests_stay_isolated():
    """Async callers running the shared manager concurrently stay isolated."""
    import asyncio

    manager = _manager(_FakeGraphRetriever(delay=0.01))

    async def run(role: int, dept: int):
        return await asyncio.to_thread(
            _execute,
            manager,
            role=role,
            dept=dept,
            top_k=_graph_only_top_k(),
        )

    alice, bob = await asyncio.gather(run(ALICE_ROLE, ALICE_DEPT), run(BOB_ROLE, BOB_DEPT))

    assert [f.fact_id for f in alice.graph_result.facts] == [ALICE_FACT_ID]
    assert [f.fact_id for f in bob.graph_result.facts] == [BOB_FACT_ID]
    assert alice.graph_result is not bob.graph_result
