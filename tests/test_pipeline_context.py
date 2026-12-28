"""
Pipeline Context 核心数据结构测试 (core/pipeline_context.py)

覆盖核心数据结构的生命周期与行为：
- RequestContext 创建、字段默认值、计时记录
- SessionState 多轮对话管理
- FIFO 6 轮限制
- Evidence Locking
- SessionState.get_or_create 单例管理
- SessionState.cleanup_expired 过期清理
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import time

import pytest

from core.pipeline_context import (
    AnswerGateResult,
    GenerationResult,
    QueryRewriteResult,
    RecallResult,
    RequestContext,
    RerankResult,
    SessionState,
)

# ── RequestContext 测试 ──


class TestRequestContext:
    """测试 RequestContext 的创建和生命周期"""

    def test_default_values(self):
        """默认字段值正确"""
        ctx = RequestContext()
        assert ctx.user_input == ""
        assert ctx.image_path is None
        assert ctx.session_id is None
        assert ctx.user_id == ""
        assert ctx.user_role_mask == 0
        assert ctx.user_dept_mask == 0
        assert ctx.degraded is False
        assert ctx.fallback_reason is None
        assert ctx.kv_pressure_at_entry == 0.0

    def test_unique_request_id(self):
        """每次创建生成唯一的 request_id"""
        ctx1 = RequestContext()
        ctx2 = RequestContext()
        assert ctx1.request_id != ctx2.request_id

    def test_request_id_length(self):
        """request_id 长度为 12（UUID 前 12 位）"""
        ctx = RequestContext()
        assert len(ctx.request_id) == 12

    def test_timestamp_auto_set(self):
        """timestamp 自动设置为当前时间"""
        before = time.time()
        ctx = RequestContext()
        after = time.time()
        assert before <= ctx.timestamp <= after

    def test_custom_user_input(self):
        """可以自定义 user_input"""
        ctx = RequestContext(user_input="测试输入", user_id="user_001")
        assert ctx.user_input == "测试输入"
        assert ctx.user_id == "user_001"

    def test_record_timing(self):
        """record_timing 记录各阶段延迟"""
        ctx = RequestContext()
        ctx.record_timing("rewrite", 10.5)
        ctx.record_timing("retrieval", 50.2)
        assert ctx.stage_timings["rewrite"] == 10.5
        assert ctx.stage_timings["retrieval"] == 50.2

    def test_get_total_latency_ms(self):
        """get_total_latency_ms 计算各阶段延迟之和"""
        ctx = RequestContext()
        ctx.record_timing("rewrite", 10.0)
        ctx.record_timing("retrieval", 50.0)
        ctx.record_timing("rerank", 20.0)
        assert ctx.get_total_latency_ms() == 80.0

    def test_get_total_latency_ms_does_not_double_count_total(self):
        """有 total 阶段时直接返回 total，不能再与分阶段求和重复累加。"""
        ctx = RequestContext()
        ctx.record_timing("rewrite", 10.0)
        ctx.record_timing("retrieval", 50.0)
        ctx.record_timing("total", 80.0)
        assert ctx.get_total_latency_ms() == 80.0

    def test_get_total_latency_ms_returns_total_when_only_total(self):
        ctx = RequestContext()
        ctx.record_timing("total", 42.5)
        assert ctx.get_total_latency_ms() == 42.5

    def test_empty_total_latency(self):
        """无阶段数据时总延迟为 0"""
        ctx = RequestContext()
        assert ctx.get_total_latency_ms() == 0.0

    def test_stage_timings_overwrite(self):
        """同一阶段重复记录会覆盖"""
        ctx = RequestContext()
        ctx.record_timing("rewrite", 10.0)
        ctx.record_timing("rewrite", 20.0)
        assert ctx.stage_timings["rewrite"] == 20.0
        assert ctx.get_total_latency_ms() == 20.0

    def test_optional_fields_default_none(self):
        """可选复杂字段默认为 None 或空"""
        ctx = RequestContext()
        assert ctx.rewrite_result is None
        assert ctx.evidence_result is None
        assert ctx.generation_result is None
        assert ctx.answer_gate_result is None

    def test_list_fields_default_empty(self):
        """列表字段默认为空"""
        ctx = RequestContext()
        assert ctx.recall_results == []
        assert ctx.union_recall_set == []
        assert ctx.rerank_results == []
        assert ctx.evidence_locked_doc_ids == []
        assert ctx.stage_timings == {}

    def test_final_response_default(self):
        """final_response 默认为空字符串"""
        ctx = RequestContext()
        assert ctx.final_response == ""


# ── SessionState 多轮对话管理 ──


class TestSessionStateDialogRounds:
    """测试 SessionState 的多轮对话管理"""

    def setup_method(self):
        """每个测试前清理全局会话"""
        SessionState._sessions.clear()

    def test_add_single_round(self):
        """添加一轮对话"""
        state = SessionState(session_id="s1")
        state.add_round("问题1", "回答1")
        assert len(state.dialog_rounds) == 1
        assert state.dialog_rounds[0]["user_input"] == "问题1"
        assert state.dialog_rounds[0]["response"] == "回答1"

    def test_add_multiple_rounds(self):
        """添加多轮对话"""
        state = SessionState(session_id="s1")
        for i in range(4):
            state.add_round(f"问题{i}", f"回答{i}")
        assert len(state.dialog_rounds) == 4

    def test_fifo_six_round_limit(self):
        """FIFO 保持最近 6 轮"""
        state = SessionState(session_id="s1")
        for i in range(10):
            state.add_round(f"问题{i}", f"回答{i}")
        assert len(state.dialog_rounds) == 6
        # 应保留最后 6 轮（第 4~9 轮）
        assert state.dialog_rounds[0]["user_input"] == "问题4"
        assert state.dialog_rounds[5]["user_input"] == "问题9"

    def test_fifo_exactly_six_rounds(self):
        """恰好 6 轮不触发淘汰"""
        state = SessionState(session_id="s1")
        for i in range(6):
            state.add_round(f"问题{i}", f"回答{i}")
        assert len(state.dialog_rounds) == 6
        assert state.dialog_rounds[0]["user_input"] == "问题0"

    def test_fifo_seventh_round_removes_first(self):
        """第 7 轮添加后移除第 1 轮"""
        state = SessionState(session_id="s1")
        for i in range(7):
            state.add_round(f"问题{i}", f"回答{i}")
        assert len(state.dialog_rounds) == 6
        # 第 0 轮被移除，现在第一轮是 "问题1"
        assert state.dialog_rounds[0]["user_input"] == "问题1"

    def test_add_round_with_rewrite(self):
        """添加带 rewrite 结果的对话轮次"""
        rewrite = QueryRewriteResult(
            rewritten_query="改写后",
            business_type="general",
            intent="general",
            requires_context=True,
        )
        state = SessionState(session_id="s1")
        state.add_round("问题", "回答", rewrite=rewrite)
        assert state.dialog_rounds[0]["rewrite"] is rewrite
        assert state.last_rewrite_result is rewrite

    def test_last_rewrite_updated(self):
        """last_rewrite_result 跟随最新一轮更新"""
        state = SessionState(session_id="s1")
        rewrite1 = QueryRewriteResult(
            rewritten_query="q1", business_type="general", intent="general", requires_context=True
        )
        rewrite2 = QueryRewriteResult(
            rewritten_query="q2", business_type="regulation", intent="compliance", requires_context=True
        )
        state.add_round("问题1", "回答1", rewrite=rewrite1)
        assert state.last_rewrite_result is rewrite1
        state.add_round("问题2", "回答2", rewrite=rewrite2)
        assert state.last_rewrite_result is rewrite2


# ── Evidence Locking ──


class TestEvidenceLocking:
    """测试证据锁定机制"""

    def test_lock_evidence(self):
        """lock_evidence 设置锁定的 doc_id 列表"""
        state = SessionState(session_id="s1")
        state.lock_evidence(["doc_001", "doc_002", "doc_003"])
        assert state.locked_doc_ids == ["doc_001", "doc_002", "doc_003"]

    def test_lock_evidence_replaces_previous(self):
        """lock_evidence 替换之前的锁定"""
        state = SessionState(session_id="s1")
        state.lock_evidence(["doc_001"])
        state.lock_evidence(["doc_002", "doc_003"])
        assert state.locked_doc_ids == ["doc_002", "doc_003"]

    def test_initial_locked_empty(self):
        """初始锁定列表为空"""
        state = SessionState(session_id="s1")
        assert state.locked_doc_ids == []


# ── get_recent_queries ──


class TestGetRecentQueries:
    """测试获取最近查询"""

    def test_get_recent_queries(self):
        """获取最近 n 轮用户查询"""
        state = SessionState(session_id="s1")
        for i in range(8):
            state.add_round(f"query_{i}", f"answer_{i}")
        recent = state.get_recent_queries(n=3)
        assert recent == ["query_5", "query_6", "query_7"]

    def test_get_recent_queries_default_six(self):
        """默认获取最近 6 轮"""
        state = SessionState(session_id="s1")
        for i in range(10):
            state.add_round(f"q_{i}", f"a_{i}")
        recent = state.get_recent_queries()
        assert len(recent) == 6

    def test_get_recent_queries_fewer_than_n(self):
        """对话轮数不足 n 时返回全部"""
        state = SessionState(session_id="s1")
        state.add_round("q1", "a1")
        state.add_round("q2", "a2")
        recent = state.get_recent_queries(n=6)
        assert recent == ["q1", "q2"]


# ── get_or_create / cleanup ──


class TestSessionManagement:
    """测试会话管理的 get_or_create 和 cleanup"""

    def setup_method(self):
        """每个测试前清理全局会话"""
        SessionState._sessions.clear()

    def test_get_or_create_new_session(self):
        """get_or_create 创建新会话"""
        state = SessionState.get_or_create("new_session")
        assert state.session_id == "new_session"
        assert "new_session" in SessionState._sessions

    def test_get_or_create_existing_session(self):
        """get_or_create 返回已有会话（不重复创建）"""
        state1 = SessionState.get_or_create("s1")
        state1.add_round("q1", "a1")
        state2 = SessionState.get_or_create("s1")
        assert state1 is state2
        assert len(state2.dialog_rounds) == 1

    def test_cleanup_expired(self):
        """cleanup_expired 清理超过 max_age 的会话"""
        state = SessionState(session_id="s1")
        state.created_at = time.time() - 7200  # 2 小时前
        SessionState._sessions["s1"] = state
        SessionState._sessions["s2"] = SessionState(session_id="s2")  # 新会话

        SessionState.cleanup_expired(max_age_seconds=3600)
        assert "s1" not in SessionState._sessions
        assert "s2" in SessionState._sessions

    def test_cleanup_keeps_fresh_sessions(self):
        """cleanup_expired 不清理未过期的会话"""
        state = SessionState(session_id="s1")
        SessionState._sessions["s1"] = state
        SessionState.cleanup_expired(max_age_seconds=3600)
        assert "s1" in SessionState._sessions


# ── Async CLIP Results ──


class TestAsyncClipResults:
    """测试异步 CLIP 补充召回结果存储"""

    def test_store_async_clip_results(self):
        """存储 CLIP 异步结果"""
        state = SessionState(session_id="s1")
        results = [
            RecallResult(doc_id="img_001", content="图片描述", score=0.9, source="clip_visual"),
            RecallResult(doc_id="img_002", content="图片描述2", score=0.85, source="clip_visual"),
        ]
        state.store_async_clip_result(results)
        assert len(state.async_clip_results) == 2
        assert state.async_clip_results[0].doc_id == "img_001"


# ── 数据类结构验证 ──


class TestDataClassStructure:
    """验证各数据类字段定义正确"""

    def test_rerank_result_fields(self):
        """RerankResult 包含所有评分字段"""
        r = RerankResult(doc_id="d1", content="text")
        assert r.ce_score_a == 0.0
        assert r.ce_score_b == 0.0
        assert r.ce_score_ensemble == 0.0
        assert r.bi_score == 0.0
        assert r.nli_score == 0.0
        assert r.final_score == 0.0

    def test_generation_result_defaults(self):
        """GenerationResult 默认值正确"""
        g = GenerationResult(answer="答案", model_used="qwen3-4b", max_tokens=512)
        assert g.has_more is False
        assert g.session_id is None
        assert g.answer_outline == []

    def test_answer_gate_result_fields(self):
        """AnswerGateResult 字段定义正确"""
        a = AnswerGateResult(
            nli_contradiction_score=0.3,
            nli_entailment_score=0.7,
            passed=True,
        )
        assert a.warning is False
        assert a.is_regulation is False

    def test_recall_result_defaults(self):
        """RecallResult 默认 metadata 为空"""
        r = RecallResult(doc_id="d1", content="c", score=0.5, source="dense_bge")
        assert r.metadata == {}


# ── Redis 会话持久化 ──


class FakeRedis:
    """最小 Redis 客户端替身，仅覆盖 SessionState 使用的方法。"""

    def __init__(self):
        self.store: dict[str, str] = {}
        self.expires: dict[str, int] = {}
        self.fail = False

    def setex(self, key, ttl, value):
        if self.fail:
            raise RuntimeError("redis down")
        self.store[key] = value
        self.expires[key] = ttl

    def get(self, key):
        if self.fail:
            raise RuntimeError("redis down")
        return self.store.get(key)

    def expire(self, key, ttl):
        if self.fail:
            raise RuntimeError("redis down")
        self.expires[key] = ttl
        return True

    def scan(self, cursor=0, match=None, count=100):
        return 0, list(self.store.keys())

    def delete(self, key):
        self.store.pop(key, None)


@pytest.fixture
def fake_redis(monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr("core.pipeline_context._get_redis_client", lambda: fake)
    return fake


class TestSessionRedisPersistence:
    """Redis 会话持久化闭环（序列化 / 反序列化 / 降级）。"""

    def setup_method(self):
        SessionState._sessions.clear()

    def test_to_dict_is_json_serializable_with_pydantic_objects(self):
        """dialog_rounds / async_clip_results 含 Pydantic 对象时仍可 JSON 序列化。"""
        state = SessionState(session_id="s")
        state.add_round(
            "问",
            "答",
            QueryRewriteResult(rewritten_query="重写", business_type="development"),
        )
        state.store_async_clip_result([RecallResult(doc_id="img", content="c", score=0.9, source="clip_visual")])
        # 不抛 TypeError 即为通过
        json.dumps(state._to_dict())

    def test_empty_session_roundtrip(self, fake_redis):
        state = SessionState.get_or_create("empty")
        loaded = SessionState._try_get_redis("empty")
        assert loaded is not None
        assert loaded.session_id == "empty"
        assert loaded.dialog_rounds == []
        assert loaded.locked_doc_ids == []
        assert loaded.async_clip_results == []
        assert loaded.created_at == state.created_at

    def test_dialog_and_rewrite_roundtrip(self, fake_redis):
        state = SessionState.get_or_create("dialog")
        rewrite = QueryRewriteResult(
            rewritten_query="法规查询",
            business_type="regulation",
            intent="compliance",
            confidence=0.8,
        )
        state.add_round("法规?", "答案", rewrite)

        loaded = SessionState._try_get_redis("dialog")
        assert loaded is not None
        assert len(loaded.dialog_rounds) == 1
        assert loaded.dialog_rounds[0]["user_input"] == "法规?"
        assert loaded.dialog_rounds[0]["response"] == "答案"
        assert isinstance(loaded.dialog_rounds[0]["rewrite"], QueryRewriteResult)
        assert loaded.dialog_rounds[0]["rewrite"].rewritten_query == "法规查询"
        assert isinstance(loaded.last_rewrite_result, QueryRewriteResult)
        assert loaded.last_rewrite_result.business_type == "regulation"

    def test_evidence_lock_roundtrip(self, fake_redis):
        state = SessionState.get_or_create("lock")
        state.lock_evidence(["doc_a", "doc_b"])

        loaded = SessionState._try_get_redis("lock")
        assert loaded is not None
        assert loaded.locked_doc_ids == ["doc_a", "doc_b"]

    def test_async_clip_recall_roundtrip(self, fake_redis):
        state = SessionState.get_or_create("clip")
        state.store_async_clip_result(
            [
                RecallResult(
                    doc_id="img_1",
                    content="图片",
                    score=0.7,
                    source="clip_visual",
                    metadata={"image_uri": "s3://x"},
                )
            ]
        )

        loaded = SessionState._try_get_redis("clip")
        assert loaded is not None
        assert len(loaded.async_clip_results) == 1
        assert isinstance(loaded.async_clip_results[0], RecallResult)
        assert loaded.async_clip_results[0].metadata == {"image_uri": "s3://x"}

    def test_ttl_refreshed_on_read(self, fake_redis):
        SessionState.get_or_create("ttl")
        fake_redis.expires["session:ttl"] = 1
        SessionState._try_get_redis("ttl")
        assert fake_redis.expires["session:ttl"] == SessionState._SESSION_REDIS_TTL

    def test_multiple_instances_share_redis_state(self, fake_redis):
        first = SessionState.get_or_create("shared")
        first.add_round("q", "a")
        second = SessionState._try_get_redis("shared")
        assert second is not None
        assert second.dialog_rounds[0]["user_input"] == "q"

    def test_redis_unavailable_falls_back_to_memory(self, monkeypatch):
        monkeypatch.setattr("core.pipeline_context._get_redis_client", lambda: None)
        state = SessionState.get_or_create("mem")
        state.add_round("q", "a")
        assert SessionState._sessions["mem"] is state
        assert len(state.dialog_rounds) == 1

    def test_redis_write_failure_does_not_raise(self, fake_redis):
        fake_redis.fail = True
        state = SessionState.get_or_create("wfail")
        state.add_round("q", "a")  # must not raise
        assert len(state.dialog_rounds) == 1

    def test_malformed_payload_falls_back(self, fake_redis):
        fake_redis.store["session:bad"] = "{not-json"
        assert SessionState._try_get_redis("bad") is None
        # get_or_create still yields a usable memory session
        state = SessionState.get_or_create("bad")
        assert state.session_id == "bad"

    def test_incompatible_schema_version_ignored(self, fake_redis):
        fake_redis.store["session:old"] = json.dumps(
            {"schema_version": 0, "session_id": "old", "created_at": time.time()}
        )
        assert SessionState._try_get_redis("old") is None


@pytest.mark.parametrize("changed", ["role", "department", "epoch"])
def test_authorized_session_scope_does_not_replay_old_evidence(fake_redis, changed):
    old = SessionState.for_identity("scope-test", "owner", 3, 7, "epoch-1")
    old.add_round("old question", "restricted old answer")
    old.lock_evidence(["restricted-doc"])
    old.store_async_clip_result(
        [RecallResult(doc_id="restricted-image", content="old", score=0.8, source="clip_visual")]
    )
    assert SessionState.for_identity("scope-test", "owner", 3, 7, "epoch-1").locked_doc_ids == ["restricted-doc"]

    role = 1 if changed == "role" else 3
    dept = 1 if changed == "department" else 7
    epoch = "epoch-2" if changed == "epoch" else "epoch-1"
    new = SessionState.for_identity("scope-test", "owner", role, dept, epoch)
    assert new.dialog_rounds == []
    assert new.locked_doc_ids == []
    assert new.async_clip_results == []
    assert new.last_rewrite_result is None
    assert new._redis_key() != old._redis_key()


def test_scoped_session_identity_is_unambiguous_and_payload_checked(fake_redis):
    first = SessionState.for_identity("c", "a:b", 1, 1, "epoch")
    first.add_round("q", "private")
    second = SessionState.for_identity("b:c", "a", 1, 1, "epoch")
    assert second._redis_key() != first._redis_key()
    assert second.dialog_rounds == []
    fake_redis.store[second._redis_key()] = fake_redis.store[first._redis_key()]
    assert SessionState._try_get_redis(second.session_id, second.owner_id, second.access_scope) is None


def test_anonymous_scoped_session_is_not_persisted(fake_redis):
    first = SessionState.for_identity("shared", "", 0, 0, "epoch")
    first.add_round("private question", "private answer")
    assert first._redis_key() not in fake_redis.store
    assert SessionState.for_identity("shared", "", 0, 0, "epoch").dialog_rounds == []


def test_scope_changes_are_isolated_in_memory_without_redis(monkeypatch):
    monkeypatch.setattr("core.pipeline_context._get_redis_client", lambda: None)
    first = SessionState.for_identity("fallback-scope-test", "owner", 3, 7, "epoch")
    first.add_round("q", "restricted")
    assert SessionState.for_identity("fallback-scope-test", "owner", 3, 7, "epoch") is first
    assert SessionState.for_identity("fallback-scope-test", "owner", 1, 7, "epoch").dialog_rounds == []


@pytest.mark.parametrize("session_id,owner_id", [(None, "owner"), ("", "owner"), ("shared", "")])
def test_missing_session_or_principal_never_persists_history(fake_redis, session_id, owner_id):
    before = dict(fake_redis.store)
    first = SessionState.for_identity(session_id, owner_id, 1, 2, "epoch")
    first.add_round("private question", "private answer")
    first.lock_evidence(["private-doc"])
    assert fake_redis.store == before
    next_turn = SessionState.for_identity(session_id, owner_id, 1, 2, "epoch")
    assert next_turn.dialog_rounds == []
    assert next_turn.locked_doc_ids == []


@pytest.mark.parametrize("field", ["owner_id", "session_id", "access_scope"])
def test_missing_redis_provenance_is_rejected(fake_redis, field):
    first = SessionState.for_identity("scoped", "owner", 1, 2, "epoch")
    first.add_round("private question", "private answer")
    payload = json.loads(fake_redis.store[first._redis_key()])
    del payload[field]
    fake_redis.store[first._redis_key()] = json.dumps(payload)
    assert SessionState._try_get_redis(first.session_id, first.owner_id, first.access_scope) is None
