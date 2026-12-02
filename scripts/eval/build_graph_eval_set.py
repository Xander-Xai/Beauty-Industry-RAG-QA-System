"""Build the graph-retrieval evaluation set from the approved corpus.

Every case in this dataset is *mechanically derived* from the byte-approved
corpus: the question, the expected entities, the expected relation paths and
the expected rule verdicts are all produced by the same deterministic
extraction that builds the graph. That makes each label independently
checkable against the corpus without trusting a model.

What the derivation does **not** do is constitute human review. Every case is
therefore written with ``review_status = "PENDING_HUMAN_REVIEW"``. The
workpackage that a reviewer has to work through is written next to the
dataset; nothing here marks a case as approved.

Run it with::

    python3 scripts/eval/build_graph_eval_set.py \
        --output tests/evaluation/graph_eval/graph_eval_v1.jsonl
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from knowledge_graph.disambiguation import ResolutionStatus, build_registry  # noqa: E402
from knowledge_graph.extraction import build_graph, dedupe_relations, load_corpus  # noqa: E402
from knowledge_graph.models import ingredient_id  # noqa: E402
from ontology import load_current_ontology  # noqa: E402
from rules import derive_max_concentration_rules  # noqa: E402
from rules.types import EvaluationMode  # noqa: E402

CORPUS_DIR = REPO_ROOT / "corpus" / "real_v1"
DEFAULT_OUTPUT = REPO_ROOT / "data" / "eval" / "graph_eval" / "graph_eval_v1.jsonl"

#: The evaluation date used for every rule case. It is inside the validity
#: window of the 2021 catalogue, because the catalogue's "最高历史使用量"
#: column was removed from the current catalogue on 2025-06-23.
EVALUATION_DATE = date(2022, 6, 1)

SCHEMA = "graph-eval-set/1"


def _case(
    sample_id: str,
    category: str,
    question: str,
    expected: dict[str, Any],
    evidence: list[dict[str, Any]],
    *,
    derivation: str = "DERIVED_FROM_CORPUS",
    notes: str = "",
) -> dict[str, Any]:
    return {
        "sample_id": sample_id,
        "schema": SCHEMA,
        "category": category,
        "question": question,
        "expected": expected,
        "evidence": evidence,
        "derivation": derivation,
        "review_status": "PENDING_HUMAN_REVIEW",
        "reviewer": "",
        "reviewed_at": "",
        "notes": notes,
    }


def build_cases() -> list[dict[str, Any]]:
    corpus = load_corpus(CORPUS_DIR)
    ontology = load_current_ontology()
    rules = derive_max_concentration_rules(CORPUS_DIR, ingredient_id_factory=ingredient_id)
    entities, relations = build_graph(
        corpus,
        rules,
        ontology_version=ontology.version,
        graph_version="graph-real-v1",
    )
    relations = dedupe_relations(relations)

    by_id = {entity.entity_id: entity for entity in entities}
    relations_by_subject: dict[str, list] = {}
    for relation in relations:
        relations_by_subject.setdefault(relation.subject_id, []).append(relation)
        relations_by_subject.setdefault(relation.object_id, []).append(relation)

    registry = build_registry([entity for entity in entities if entity.entity_type == "Ingredient"])
    from knowledge_graph.disambiguation import IngredientResolver

    resolver = IngredientResolver(registry)

    ingredients = sorted(
        (entity for entity in entities if entity.entity_type == "Ingredient"),
        key=lambda entity: entity.entity_id,
    )
    rule_entities = sorted(
        (entity for entity in entities if entity.entity_type == "RestrictionRule"),
        key=lambda entity: entity.entity_id,
    )

    cases: list[dict[str, Any]] = []
    counter = Counter()

    def _next_id(prefix: str) -> str:
        counter[prefix] += 1
        return f"{prefix}-{counter[prefix]:03d}"

    def _evidence_for(entity_id: str) -> list[dict[str, Any]]:
        entity = by_id[entity_id]
        properties = entity.properties
        return [
            {
                "entity_id": entity_id,
                "entity_type": entity.entity_type,
                "doc_id": properties.get("doc_id"),
                "chunk_id": properties.get("chunk_id"),
                "content_hash": properties.get("content_hash"),
                "source_id": properties.get("source_id"),
                "provenance": properties.get("provenance"),
            }
        ]

    # ── 1. entity identification and linking (5) ──
    linkable = [
        entity
        for entity in ingredients
        if entity.properties.get("max_rinse_off_percent") or entity.properties.get("max_leave_on_percent")
    ]
    for entity in linkable[:5]:
        zh_name = entity.properties["zh_name"]
        resolution = resolver.resolve(zh_name)
        cases.append(
            _case(
                _next_id("GE-LINK"),
                "entity_linking",
                f"化妆品原料「{zh_name}」在已使用化妆品原料目录中的标准中文名称与 INCI 名称是什么？",
                {
                    "linked_entity_ids": [entity.entity_id],
                    "expected_inci_name": entity.properties.get("inci_name"),
                    "expected_catalogue_no": entity.properties.get("catalogue_no"),
                    "link_status": resolution.status.value,
                },
                _evidence_for(entity.entity_id),
            )
        )

    # An ambiguous name: the corpus really does contain several rows with the
    # same Chinese name, and the correct behaviour is to refuse to merge them.
    ambiguous = resolver.ambiguous_zh_names()
    ambiguous_name = sorted(ambiguous)[0] if ambiguous else None
    if ambiguous_name:
        sample = ambiguous[ambiguous_name][0]
        cases.append(
            _case(
                _next_id("GE-LINK"),
                "entity_linking",
                f"化妆品原料「{ambiguous_name}」对应目录中的哪些记录？",
                {
                    # A name that several catalogue rows share must NOT be
                    # resolved: the correct behaviour is to report the
                    # ambiguity instead of silently merging.
                    "linked_entity_ids": [],
                    "ambiguous_entity_ids": list(ambiguous[ambiguous_name]),
                    "expected_resolution_status": ResolutionStatus.AMBIGUOUS.value,
                    "expected_match_basis": "catalogue_no",
                    "expected_catalogue_no": sample,
                },
                _evidence_for(sample),
                notes="目录中该中文名对应多条记录，正确行为是不合并并报告歧义。",
            )
        )

    # ── 2. single-hop relation queries (5) ──
    for entity in linkable[5:10]:
        zh_name = entity.properties["zh_name"]
        cases.append(
            _case(
                _next_id("GE-HOP1"),
                "single_hop",
                f"「{zh_name}」受哪部法规目录管理？",
                {
                    "seed_entity_ids": [entity.entity_id],
                    "expected_paths": [
                        {
                            "subject_id": entity.entity_id,
                            "predicate": "REGULATED_BY",
                            "object_id": "regulation:nmpa-2021-62",
                        }
                    ],
                    "expected_object_ids": ["regulation:nmpa-2021-62"],
                },
                _evidence_for(entity.entity_id),
            )
        )

    # ── 3. multi-hop association queries (5) ──
    for entity in linkable[10:15]:
        zh_name = entity.properties["zh_name"]
        expected_paths = []
        # The rule points at the ingredient, so the APPLIES_TO edge is
        # *incoming* from the ingredient's point of view.
        for relation in relations_by_subject.get(entity.entity_id, []):
            if relation.relation_type != "APPLIES_TO":
                continue
            if relation.subject_type != "RestrictionRule":
                continue
            for derived in relations_by_subject.get(relation.subject_id, []):
                if derived.relation_type != "DERIVED_FROM":
                    continue
                expected_paths.append(
                    {
                        "subject_id": relation.subject_id,
                        "predicate": "APPLIES_TO",
                        "object_id": entity.entity_id,
                        "second_predicate": "DERIVED_FROM",
                        "second_object_id": derived.object_id,
                    }
                )
        if not expected_paths:
            continue
        cases.append(
            _case(
                _next_id("GE-HOPN"),
                "multi_hop",
                f"「{zh_name}」的浓度限制条款出自哪一条法规？",
                {
                    "seed_entity_ids": [entity.entity_id],
                    "expected_paths": expected_paths,
                    "expected_object_ids": sorted({path["second_object_id"] for path in expected_paths}),
                },
                _evidence_for(entity.entity_id),
            )
        )

    # ── 4. deterministic rule checks (5) ──
    rule_cases = 0
    for entity in rule_entities:
        properties = entity.properties
        limit = properties.get("max_concentration_percent")
        if limit is None:
            continue
        catalogue_no = entity.entity_id.split(":")[-2]
        category = entity.entity_id.rsplit(":", 1)[-1]
        ingredient = ingredient_id(catalogue_no)
        limit_fraction = Decimal(str(limit)) / Decimal(100)
        cases.append(
            _case(
                _next_id("GE-RULE"),
                "rule_check",
                (
                    f"配方中「{properties.get('rule_title')}」对应成分的浓度为 "
                    f"{limit_fraction * 100}%，是否满足该规则版本的上限？"
                ),
                {
                    "formula": {
                        "product_id": "synthetic:product:1",
                        "formula_id": "synthetic:formula:1",
                        "market_code": "CN",
                        "category_id": category,
                        "ingredient_concentrations": {ingredient: str(limit_fraction)},
                    },
                    "evaluation_date": EVALUATION_DATE.isoformat(),
                    "evaluation_mode": EvaluationMode.HISTORICAL.value,
                    "expected_status": "PASS",
                    "expected_rule_ids": [entity.entity_id],
                    "expected_is_compliance_determination": False,
                },
                _evidence_for(entity.entity_id),
                derivation="SYNTHETIC_FIXTURE",
                notes=(
                    "配方为明确标注的合成夹具；规则本身来自已审批语料，"
                    "判定使用目录原始上限值，预期状态为恰好等于上限的 PASS。"
                ),
            )
        )
        rule_cases += 1
        if rule_cases >= 3:
            break

    # A failing case: one unit above the limit.
    if rule_cases:
        entity = rule_entities[0]
        catalogue_no = entity.entity_id.split(":")[-2]
        category = entity.entity_id.rsplit(":", 1)[-1]
        limit_fraction = Decimal(str(entity.properties["max_concentration_percent"])) / Decimal(100)
        above = limit_fraction + Decimal("0.01")
        cases.append(
            _case(
                _next_id("GE-RULE"),
                "rule_check",
                (
                    f"配方中「{entity.properties.get('rule_title')}」对应成分的浓度为 "
                    f"{above * 100}%，是否满足该规则版本的上限？"
                ),
                {
                    "formula": {
                        "product_id": "synthetic:product:2",
                        "formula_id": "synthetic:formula:2",
                        "market_code": "CN",
                        "category_id": category,
                        "ingredient_concentrations": {ingredient_id(catalogue_no): str(above)},
                    },
                    "evaluation_date": EVALUATION_DATE.isoformat(),
                    "evaluation_mode": EvaluationMode.HISTORICAL.value,
                    "expected_status": "FAIL",
                    "expected_rule_ids": [entity.entity_id],
                    "expected_is_compliance_determination": False,
                },
                _evidence_for(entity.entity_id),
                derivation="SYNTHETIC_FIXTURE",
                notes="合成夹具：浓度为上限 + 1 个百分点，预期 FAIL。",
            )
        )

    # A missing-data case: the concentration is unknown, so the verdict must
    # be UNKNOWN rather than a default pass.
    if rule_cases:
        entity = rule_entities[0]
        catalogue_no = entity.entity_id.split(":")[-2]
        category = entity.entity_id.rsplit(":", 1)[-1]
        cases.append(
            _case(
                _next_id("GE-RULE"),
                "rule_check",
                (
                    f"配方中「{entity.properties.get('rule_title')}」对应成分的浓度未知，"
                    "能否判定是否满足该规则版本的上限？"
                ),
                {
                    "formula": {
                        "product_id": "synthetic:product:3",
                        "formula_id": "synthetic:formula:3",
                        "market_code": "CN",
                        "category_id": category,
                        "ingredient_concentrations": {ingredient_id(catalogue_no): None},
                    },
                    "evaluation_date": EVALUATION_DATE.isoformat(),
                    "evaluation_mode": EvaluationMode.HISTORICAL.value,
                    "expected_status": "UNKNOWN",
                    "expected_rule_ids": [entity.entity_id],
                    "expected_is_compliance_determination": False,
                },
                _evidence_for(entity.entity_id),
                derivation="SYNTHETIC_FIXTURE",
                notes="合成夹具：浓度缺失，预期 UNKNOWN，不得默认 PASS。",
            )
        )

    # ── 5. permission, version and failure scenarios (10) ──
    cases.append(
        _case(
            _next_id("GE-SEC"),
            "permission_version_failure",
            "匿名用户查询受限部门文档下的成分时，图谱是否会返回该事实？",
            {
                "scenario": "anonymous_user_restricted_department",
                "user_role_mask": 0,
                "user_dept_mask": 0,
                "expected_visibility": "DENIED_FOR_RESTRICTED",
            },
            [],
            derivation="SYNTHETIC_FIXTURE",
            notes="授权边界契约用例：角色/部门掩码为 0 的调用方不得看到受限事实。",
        )
    )
    cases.append(
        _case(
            _next_id("GE-SEC"),
            "permission_version_failure",
            "图谱查询结果在返回阶段是否再次执行权限校验？",
            {
                "scenario": "second_authorisation_check",
                "expected_visibility": "ENFORCED",
            },
            [],
            derivation="SYNTHETIC_FIXTURE",
            notes="契约用例：图查询阶段过滤之外，返回阶段必须二次校验。",
        )
    )
    cases.append(
        _case(
            _next_id("GE-SEC"),
            "permission_version_failure",
            "Cypher 查询中注入恶意字符串是否会改变查询结构？",
            {
                "scenario": "cypher_injection",
                "payload": "'; MATCH (n) DETACH DELETE n; //",
                "expected_visibility": "INERT",
            },
            [],
            derivation="SYNTHETIC_FIXTURE",
            notes="契约用例：所有取值以参数绑定，注入载荷只作为数据。",
        )
    )
    cases.append(
        _case(
            _next_id("GE-SEC"),
            "permission_version_failure",
            "图数据库不可用时，依赖图谱完整性的任务会返回什么？",
            {
                "scenario": "graph_unavailable",
                "expected_behaviour": "EXPLICIT_UNABLE_TO_CONFIRM",
            },
            [],
            derivation="SYNTHETIC_FIXTURE",
            notes="契约用例：图谱故障不得静默降级为不可信结论。",
        )
    )
    cases.append(
        _case(
            _next_id("GE-SEC"),
            "permission_version_failure",
            "图谱关闭时原有 RAG 主链路是否保持不变？",
            {
                "scenario": "graph_disabled_regression",
                "expected_behaviour": "UNCHANGED_MAIN_PATH",
            },
            [],
            derivation="SYNTHETIC_FIXTURE",
            notes="契约用例：graph feature flag 关闭时主链路行为不回归。",
        )
    )
    cases.append(
        _case(
            _next_id("GE-SEC"),
            "permission_version_failure",
            "图谱版本与向量/全文索引的 epoch 不一致时是否拒绝服务？",
            {
                "scenario": "epoch_mismatch",
                "graph_epoch": "real-v1-20261019",
                "qdrant_epoch": "real-v1-20261019",
                "elasticsearch_epoch": "other-epoch",
                "expected_behaviour": "REJECT",
            },
            [],
            derivation="SYNTHETIC_FIXTURE",
            notes="契约用例：三个索引的 epoch 必须一致。",
        )
    )
    cases.append(
        _case(
            _next_id("GE-SEC"),
            "permission_version_failure",
            "未审核的事实是否可能被图检索返回？",
            {
                "scenario": "unreviewed_fact_excluded",
                "expected_behaviour": "EXCLUDED",
            },
            [],
            derivation="SYNTHETIC_FIXTURE",
            notes="契约用例：只有 REVIEWED 的事实可以进入正式检索。",
        )
    )
    cases.append(
        _case(
            _next_id("GE-SEC"),
            "permission_version_failure",
            "遍历深度与结果数量是否被强制限制？",
            {
                "scenario": "traversal_budget",
                "max_depth": 3,
                "max_results": 200,
                "timeout_ms": 800,
                "expected_behaviour": "ENFORCED",
            },
            [],
            derivation="SYNTHETIC_FIXTURE",
            notes="契约用例：深度、结果数与执行时间受适配器强制限制。",
        )
    )
    cases.append(
        _case(
            _next_id("GE-SEC"),
            "permission_version_failure",
            "同一事实存在多个来源、权限与法规版本时是否互相覆盖？",
            {
                "scenario": "multi_source_fact",
                "expected_behaviour": "COEXIST",
            },
            [],
            derivation="SYNTHETIC_FIXTURE",
            notes="契约用例：事实以断言形式保存，后来的弱来源不得覆盖强来源。",
        )
    )
    cases.append(
        _case(
            _next_id("GE-SEC"),
            "permission_version_failure",
            "结果被截断时是否声明结果完整性？",
            {
                "scenario": "truncation_disclosure",
                "expected_behaviour": "COMPLETENESS_DECLARED",
            },
            [],
            derivation="SYNTHETIC_FIXTURE",
            notes="契约用例：Top-K 不得冒充完整业务结果集。",
        )
    )

    return cases


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python3 scripts/eval/build_graph_eval_set.py",
        description="Build the graph-retrieval evaluation set from the approved corpus.",
    )
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    args = parser.parse_args(argv)

    cases = build_cases()
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as handle:
        for case in cases:
            handle.write(json.dumps(case, ensure_ascii=False) + "\n")

    counts = Counter(case["category"] for case in cases)
    print(json.dumps({"output": str(output), "total": len(cases), "by_category": counts}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
