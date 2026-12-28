"""Ticket 07 observability fixes: dashboard p50 label, exporter gauge wiring,
injection-refusal metric, answer-gate/admission counters, lock safety and alert rule."""

from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from monitoring.otel_tracer import MetricsCollector

REPO_ROOT = Path(__file__).resolve().parents[2]
DASHBOARD_PATH = REPO_ROOT / "monitoring/grafana/dashboards/rag-overview.json"
ALERTS_PATH = REPO_ROOT / "monitoring/prometheus/alerts.yml"


def _dashboard_panel(title: str) -> dict:
    dashboard = json.loads(DASHBOARD_PATH.read_text(encoding="utf-8"))
    return next(panel for panel in dashboard["panels"] if panel["title"] == title)


class TestDashboardQuantileLabel:
    def test_p50_panel_uses_canonical_0_5_quantile_label(self):
        panel = _dashboard_panel("p50 request latency")
        expr = panel["targets"][0]["expr"]
        assert 'quantile="0.5"' in expr
        assert 'quantile="0.50"' not in expr
        assert 'quantile="0.5"' in panel["description"]
        assert 'quantile="0.50"' not in panel["description"]


class TestExporterStateMetricWiring:
    def _reset_routes_metrics(self, monkeypatch):
        from api import routes

        monkeypatch.setattr(routes, "_metrics", None)
        return routes

    def test_disabled_exporter_publishes_zero_gauge_on_tracer_init(self, monkeypatch):
        from monitoring import otel_tracer as ot

        routes = self._reset_routes_metrics(monkeypatch)
        monkeypatch.setenv("OTEL_EXPORT_ENABLED", "false")
        ot.OpenTelemetryTracer()
        text = routes.get_metrics().to_prometheus_text()
        assert "rag_otel_exporter_enabled 0.0" in text

    def test_enabled_exporter_publishes_one_gauge_on_tracer_init(self, monkeypatch):
        from monitoring import otel_tracer as ot

        routes = self._reset_routes_metrics(monkeypatch)
        monkeypatch.setenv("OTEL_EXPORT_ENABLED", "true")
        monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://collector:4318")
        monkeypatch.setattr(ot, "build_resource", lambda _config: None)
        monkeypatch.setattr(ot, "build_span_processor", lambda _config: (MagicMock(), ot.ExporterState.ENABLED, "fake"))

        import opentelemetry.trace as otel_trace

        class FakeProvider:
            def add_span_processor(self, processor):
                self.processor = processor

        monkeypatch.setattr(otel_trace, "set_tracer_provider", lambda _provider: None)
        monkeypatch.setattr(otel_trace, "get_tracer", lambda _name: object())
        monkeypatch.setattr("opentelemetry.sdk.trace.TracerProvider", FakeProvider)

        tracer = ot.OpenTelemetryTracer()
        assert tracer.exporter_state == ot.ExporterState.ENABLED
        text = routes.get_metrics().to_prometheus_text()
        assert "rag_otel_exporter_enabled 1.0" in text


class TestInjectionRefusalMetric:
    def test_injection_refusal_emits_action_counter(self):
        from core.pipeline_context import RequestContext

        collector = MetricsCollector()
        ctx = RequestContext(user_input="q", user_id="u")
        ctx.injection_scanned = 2
        ctx.injection_quarantined_doc_ids = ["doc-a"]
        ctx.injection_refused = True
        collector.record_request(ctx)

        assert collector._counters["injection.scan.action.refused"] == 1
        rendered = collector.to_prometheus_text()
        assert "rag_injection_scan_action_refused 1" in rendered
        # Existing injection metric names must be preserved.
        assert "rag_injection_scan_documents 2" in rendered
        assert "rag_injection_scan_action_quarantined 1" in rendered

    def test_no_refusal_does_not_increment_refusal_counter(self):
        from core.pipeline_context import RequestContext

        collector = MetricsCollector()
        ctx = RequestContext(user_input="q", user_id="u")
        ctx.injection_scanned = 1
        collector.record_request(ctx)
        assert collector._counters.get("injection.scan.action.refused", 0) == 0


class TestAnswerGateAndAdmissionCounters:
    def test_answer_gate_total_increments_when_decision_recorded(self):
        from core.pipeline_context import AnswerGateResult, RequestContext

        collector = MetricsCollector()
        ctx = RequestContext(user_input="q", user_id="u")
        ctx.answer_gate_result = AnswerGateResult(
            nli_contradiction_score=0.1,
            nli_entailment_score=0.9,
            passed=True,
        )
        collector.record_request(ctx)
        collector.record_request(ctx)
        assert collector._counters["answer_gate.total"] == 2
        assert "rag_answer_gate_total 2" in collector.to_prometheus_text()

    def test_pipeline_check_admission_sets_admitted_flag_for_metrics(self):
        from core.pipeline import OnlineRAGPipeline
        from core.pipeline_context import QueryRewriteResult, RequestContext

        pipeline = OnlineRAGPipeline.__new__(OnlineRAGPipeline)
        pipeline._admission = MagicMock()
        pipeline._admission.admit.return_value = (True, "admitted", "P1")
        pipeline._admission.get_pressure.return_value = 0.25

        ctx = RequestContext(user_input="q", user_id="u")
        ctx.rewrite_result = QueryRewriteResult(
            rewritten_query="q",
            requires_context=False,
            business_type="general",
            intent="ingredient",
        )
        admitted, reason, priority = pipeline._check_admission(ctx)
        assert admitted is True

        collector = MetricsCollector()
        collector.record_request(ctx)
        assert collector._counters["admission.total"] == 1
        assert collector._counters["admission.admitted"] == 1
        assert "admission.rejected" not in collector._counters

    def test_pipeline_handle_rejection_sets_rejected_flag_for_metrics(self):
        from core.pipeline import OnlineRAGPipeline
        from core.pipeline_context import QueryRewriteResult, RequestContext

        pipeline = OnlineRAGPipeline.__new__(OnlineRAGPipeline)
        ctx = RequestContext(user_input="q", user_id="u")
        ctx.rewrite_result = QueryRewriteResult(
            rewritten_query="q",
            requires_context=False,
            business_type="general",
            intent="ingredient",
        )
        with patch("core.pipeline.log_audit_event"):
            pipeline._handle_rejection(ctx, "soft_stop")

        collector = MetricsCollector()
        collector.record_request(ctx)
        assert collector._counters["admission.total"] == 1
        assert collector._counters["admission.rejected"] == 1
        assert "admission.admitted" not in collector._counters


class _SpyLock:
    """Reentrant lock wrapper that records acquisitions."""

    def __init__(self):
        self._inner = threading.RLock()
        self.entries = 0

    def __enter__(self):
        self.entries += 1
        return self._inner.__enter__()

    def __exit__(self, *exc):
        return self._inner.__exit__(*exc)


class TestMetricsCollectorLocking:
    def test_every_mutation_and_read_path_uses_reentrant_lock(self):
        from core.pipeline_context import RequestContext

        collector = MetricsCollector()
        spy = _SpyLock()
        collector._lock = spy

        operations = [
            lambda: collector.increment("lock.counter"),
            lambda: collector.set_gauge("lock.gauge", 1.0),
            lambda: collector.observe_histogram("lock.hist", 1.0),
            lambda: collector.set_active_requests(1),
            lambda: collector.set_exporter_state("enabled"),
            lambda: collector.set_redis_degraded(True),
            lambda: collector.record_injection_scan(scanned=1, flagged=0, downweighted=0, quarantined=0),
            lambda: collector.record_request(RequestContext(user_input="q", user_id="u")),
            lambda: collector.get_stats(),
            lambda: collector.to_prometheus_text(),
        ]
        for operation in operations:
            before = spy.entries
            operation()
            assert spy.entries > before

    def test_lock_is_reentrant(self):
        collector = MetricsCollector()
        with collector._lock:
            with collector._lock:
                collector.increment("nested.counter")
        assert collector._counters["nested.counter"] == 1

    def test_concurrent_updates_and_snapshots_are_consistent(self):
        collector = MetricsCollector()
        errors: list[BaseException] = []
        workers = 8
        iterations = 300
        barrier = threading.Barrier(workers)

        def writer(worker_id: int):
            try:
                barrier.wait(timeout=5)
                for i in range(iterations):
                    collector.increment("concurrent.requests")
                    collector.observe_histogram("concurrent.latency", float(i))
                    if i % 25 == 0:
                        collector.to_prometheus_text()
                        collector.get_stats()
            except BaseException as exc:  # pragma: no cover - surfaced below
                errors.append(exc)

        threads = [threading.Thread(target=writer, args=(i,)) for i in range(workers)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=15)

        assert not errors, errors
        assert collector._counters["concurrent.requests"] == workers * iterations
        assert len(collector._histograms["concurrent.latency"]) <= 1000
        assert collector.get_stats()["counters"]["concurrent.requests"] == workers * iterations


class TestInjectionRefusalAlertRule:
    def test_alert_rule_for_injection_refusals_references_real_emitted_series(self):
        yaml = pytest.importorskip("yaml")
        doc = yaml.safe_load(ALERTS_PATH.read_text(encoding="utf-8"))
        rules = [rule for group in doc["groups"] for rule in group["rules"]]
        matching = [rule for rule in rules if "rag_injection_scan_action_refused" in rule["expr"]]
        assert matching, "expected an alert rule for injection-scan refusals"
        rule = matching[0]
        assert rule["labels"]["severity"] in {"critical", "warning", "info"}
        assert re.search(r"\b(increase|rate)\(", rule["expr"])

        from core.pipeline_context import RequestContext

        collector = MetricsCollector()
        ctx = RequestContext(user_input="q", user_id="u")
        ctx.injection_scanned = 1
        ctx.injection_refused = True
        collector.record_request(ctx)
        assert "rag_injection_scan_action_refused" in collector.to_prometheus_text()
