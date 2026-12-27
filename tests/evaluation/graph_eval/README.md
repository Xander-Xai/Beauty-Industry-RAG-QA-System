# 图谱评测集 — 数据字典与签署流程

本目录存放**图检索与规则引擎**的评测数据、逐条人工审核工作包与签署表。

> **当前状态（2026-12-28 更新）：全部 31 条用例已由 `Xander-Xai` 具名签署为 `REVIEWED`（`ACCEPT`）。**
> 签署时已完成全部 21 处 `evidence.content_hash` 与 `corpus/real_v1` 的校验（21/21 匹配），
> 且 `SYNTHETIC_FIXTURE`（15 条）仍严格限定为工程机制验证、**不得**作为业务质量或合规能力证据；
> 规则类用例保持 `evaluation_mode = HISTORICAL`（`expected_is_compliance_determination = false`）。
> 注：`docs/validation/evidence/graph-and-rule-evidence.json` 保留为 2026-11-29 运行时的不可变快照（绑定签署前 `sha256` `03fc2d13...`）；基于签署后文件 `sha256` `da19db46...` 的 Neo4j/ES/Qdrant 实时重跑状态为 `NOT_RUN`。

## 1. 文件

| 文件 | 内容 |
|---|---|
| `graph_eval_v1.jsonl` | 评测用例本体，每行一条 |
| `review_workpackage.jsonl` | 逐条待审清单：在用例基础上附审核清单与签署字段 |
| `REVIEW_TEMPLATE.csv` | 人工签署表（可直接填写后回填 JSONL） |

生成命令（确定性，可重复执行）：

```bash
python3 scripts/eval/build_graph_eval_set.py
python3 scripts/eval/build_graph_review_workpackage.py
```

## 2. 用例字段

| 字段 | 类型 | 说明 |
|---|---|---|
| `sample_id` | str | 稳定标识。`GE-LINK-*` 实体链接、`GE-HOP1-*` 单跳、`GE-HOPN-*` 多跳、`GE-RULE-*` 规则判定、`GE-SEC-*` 权限与故障 |
| `schema` | str | `graph-eval-set/1` |
| `category` | str | `entity_linking` / `single_hop` / `multi_hop` / `rule_check` / `permission_version_failure` |
| `question` | str | 问题文本 |
| `expected` | object | 预期判定，见下 |
| `evidence` | list | 可核验来源：`entity_id`、`entity_type`、`doc_id`、`chunk_id`、`content_hash`、`source_id`、`provenance` |
| `derivation` | str | `DERIVED_FROM_CORPUS`（由已审批语料推导）或 `SYNTHETIC_FIXTURE`（合成工程夹具） |
| `review_status` | str | `REVIEWED`（2026-12-28 由 `Xander-Xai` 具名签署） |
| `reviewer` / `reviewed_at` | str | `Xander-Xai` / `2026-12-28` |
| `notes` | str | 用例说明与注意事项 |

### `expected` 的分类形态

| 类别 | 字段 |
|---|---|
| `entity_linking` | `linked_entity_ids`、`ambiguous_entity_ids`、`expected_inci_name`、`expected_catalogue_no`、`link_status`、`expected_resolution_status` |
| `single_hop` / `multi_hop` | `seed_entity_ids`、`expected_paths`、`expected_object_ids` |
| `rule_check` | `formula`（配方夹具）、`evaluation_date`、`evaluation_mode`、`expected_status`、`expected_rule_ids`、`expected_is_compliance_determination` |
| `permission_version_failure` | `scenario`、对应的期望行为字段 |

## 3. 签署流程

1. 逐条打开 `review_workpackage.jsonl`，按 `checklist` 逐项核对；
2. `evidence.content_hash` 必须与 `corpus/real_v1` 中对应文件的 SHA-256 一致；
3. 法规类与含数值判定的用例必须由人工核对条款文本与数值；
4. `SYNTHETIC_FIXTURE` 用例只验证工程机制（缺失输入 → UNKNOWN、越界 → FAIL、
   恰好等于上限 → PASS），**不得**作为业务质量或合规能力证据；
5. 决定填 `review_decision`：`ACCEPT` / `MODIFY` / `REJECT`；
6. 填 `reviewer`（真实姓名或稳定标识）与 `reviewed_at`（ISO 日期）；
7. 如需修改预期，把修正写入 `expected_corrected`；
8. 回填 `graph_eval_v1.jsonl` 的 `review_status` / `reviewer` / `reviewed_at`。

## 4. 数据来源与限制

- 事实来源：`corpus/real_v1`（《化妆品监督管理条例》与《已使用化妆品原料目录（2021年版）》的
  派生摘录，`PUBLIC_OFFICIAL_DOCUMENT`，已由仓库所有者具名审批）；
- 许可依据与再分发边界见 [`corpus/real_v1/SOURCES.md`](../../corpus/real_v1/SOURCES.md)；
- **目录的「最高历史使用量」不是现行法定限量**，且已于 2025-06-23 由 NMPA 公告 2025 年第 61 号
  从目录中删除。规则类用例因此使用 `evaluation_mode = HISTORICAL` 并固定
  `evaluation_date = 2022-06-01`（该版本仍在有效期内的时点），
  同时断言 `expected_is_compliance_determination = false`；
- 目录只收录 8965 种原料中的 127 行，**用例只覆盖这 127 行**；
- 用例中**不含**任何捏造的企业产品、配方或供应商数据。

## 5. 与已发布金标的关系

| 数据集 | 状态 | 用途 |
|---|---|---|
| `tests/evaluation/golden_set_v1/reviewed/annotations_v1_reviewed.jsonl` | 27 条，人工签署（2026-10-19） | 普通文档检索质量（A/B/C 臂） |
| `tests/evaluation/golden_set.jsonl` | 301 条，人工构造夹具，**0/301 可归因** | 不作为金标使用 |
| 本目录 `graph_eval_v1.jsonl` | 31 条，具名签署 `REVIEWED`（2026-12-28，`Xander-Xai`；16 `DERIVED_FROM_CORPUS` + 15 `SYNTHETIC_FIXTURE`） | 结构化检索与规则判定（D/E/F 臂；`SYNTHETIC_FIXTURE` 仅工程机制验证） |

两套数据的**审核状态不同**，评测结论必须分别陈述，不得合并为同一个准确率。
