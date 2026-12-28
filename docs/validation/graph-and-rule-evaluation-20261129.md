# 图谱与规则引擎评测报告

- 快照日期：2026-11-29
- 相关文档：[图谱能力说明](../graph-capability.md) · [ADR-002](../decisions/ADR-002-knowledge-graph.md) · [证据地图](../evidence-map.md)
- 口径：所有数字都来自本次真实运行；未执行的指标记为 `null` 或 `PENDING`，**没有**填造的值。
- 证据包：[`docs/validation/evidence/graph-and-rule-evidence.json`](evidence/graph-and-rule-evidence.json) 与 [`docs/validation/evidence/graph-and-rule-per-sample.jsonl`](evidence/graph-and-rule-per-sample.jsonl)——逐样本数据已提交，可离线复算本文中的每一个数字。

> **2026-12-28 / 2026-12-29 签署后补充说明（post-sign-off addendum）**
>
> - **签署结果：** `tests/evaluation/graph_eval/graph_eval_v1.jsonl` 的 31 条用例已由 `Xander-Xai` 于 2026-12-28 全部具名签署为 `REVIEWED`（`ACCEPT`）；Issue #190 已关闭（`2026-12-27T17:59:36Z`），签署提交为 `26d3d29`。签署后数据集 SHA-256 为 `da19db469502593e9bc48ccf620124d6a613977a4e4e8d260fc59ce7b154ce0f`。
> - **下方正文与证据快照：** 本文第 1–9 节保留 2026-11-29 的原始运行记录与指标；其中出现的 `PENDING_HUMAN_REVIEW` / 空 `reviewer` 表述对应**不可变的签署前快照** `docs/validation/evidence/graph-and-rule-evidence.json`，该快照仍绑定签署前数据集 SHA-256 `03fc2d136bcdc28c86ccf0be65edc141c099394e85fc42cbfb03770ea32604a9`，未回写签署状态或哈希。
> - **签署后实跑：** 基于签署后文件 `da19db46…` 的 Neo4j/ES/Qdrant 实时重跑状态为 **`NOT_RUN`**；不得把下方 2026-11-29 的签署前运行表述为签署后复验。
> - **证据范围：** 31 条中 16 条为 `DERIVED_FROM_CORPUS`、15 条为 `SYNTHETIC_FIXTURE`；其中 5 条 `HISTORICAL` `rule_check` 用例与全部 `SYNTHETIC_FIXTURE` 用例仅用于验证工程机制，**不构成业务质量或合规裁决**。
> - **2026-12-29 评审后续修复：** `04a`（`3788712`）与 `04b`（`de08e45`）已落实统一图能力门禁（canonical gate enforcement）、图路径降级传播到请求级并使共享答案缓存写入绕过（degradation → cache bypass）、图投影保留真实 RBAC mask、硬化并发隔离测试、修正图关系批量写入计数与 SQL 截断边界。

## 1. 环境

| 组件 | 版本 | 说明 |
|---|---|---|
| Neo4j | 5.26.0 Community（单节点本机） | 图谱存储，真实服务 |
| Elasticsearch | 8.11.0（单节点本机，认证） | BM25 路径 |
| Qdrant | 1.16.2（单节点本机） | Dense 路径 |
| BGE | `BAAI/bge-base-zh-v1.5`（本地权重） | 文本向量，768 维 |
| Redis | 7（会话与 L2 缓存） | — |
| 语料 | `corpus/real_v1`，`corpus_version = real-v1-20261019` | 209 篇逻辑文档 / 212 切块，`PUBLIC_OFFICIAL_DOCUMENT` |
| 金标 | `tests/evaluation/golden_set_v1/reviewed/annotations_v1_reviewed.jsonl` | 27 条，2026-10-19 具名签署 |
| 图谱评测集 | `tests/evaluation/graph_eval/graph_eval_v1.jsonl` | 31 条，从已审批语料机械推导，**全部 PENDING_HUMAN_REVIEW** |

ES 实验索引 `cosmetics_docs_exp_v3_approved` 的 `content_sha256` 为
`38849be7fe8ce077ea5a5e61fa1fa3909143b8a9088dd55d372b3d1c64711a1c`，
与已发布的 [Real Corpus V1 approved BM25 run](real-v1-approved-bm25-run.md) 中记录的索引指纹**完全一致**。

## 2. 检索臂（A/B/C）— 27 份人工签署金标

执行命令：

```bash
CONFIG_PATH=<isolated-config> ELASTICSEARCH_USERNAME=elastic ELASTICSEARCH_PASSWORD=*** \
python3 -m benchmarks.retrieval_benchmark \
  --executor real --allow-dirty --configs bm25,dense,hybrid_rrf \
  --dataset tests/evaluation/golden_set_v1/reviewed/annotations_v1_reviewed.jsonl \
  --top-k 10 --require-contract --require-integrity --require-results \
  --output-dir artifacts/benchmarks/retrieval-ablation-20261129
```

| 臂 | Recall@1 | Recall@3 | Recall@5 | Recall@10 | MRR@10 | NDCG@10 | P50 | P95 | P99 |
|---|---|---|---|---|---|---|---|---|---|
| A BM25 | 0.2963 | 0.4074 | 0.5185 | **0.7037** | 0.4088 | 0.4698 | 17.9 ms | 29.9 ms | 737.0 ms |
| B Dense | 0.4815 | 0.7778 | 0.8889 | **0.9630** | 0.6725 | 0.7376 | 81.1 ms | 125.4 ms | 761.0 ms |
| C Hybrid RRF | 0.6296 | 0.7778 | 0.8148 | **0.8889** | 0.7253 | 0.7586 | 123.8 ms | 160.0 ms | 765.2 ms |

要点：

1. **A 臂复现了已发布结果**：BM25 的 Recall@10 = 0.7037、MRR@10 = 0.4088、
   NDCG@10 = 0.4698 与已发布运行逐位一致。这是一次可复现性交叉验证。
2. **B 与 C 是本仓库第一次得到的真实 Dense / Hybrid 指标**。
   在此之前这两项在架构基线里记为 `PENDING`（缺 BGE 权重）。
3. **样本量只有 27，差异不构成统计显著结论。** 0.7037 与 0.9630 之间的差
   在 n=27 下不能排除抽样波动；这些数字只能作为后续实验的基线，不能作为
   「Dense 优于 BM25」的结论。
4. **C 臂的 Recall@10 低于 B 臂**，而 MRR/NDCG 高于 B 臂：RRF 融合把两个通道的
   互补性换成了 Top-10 覆盖下降。现有 `retrieval.rrf.weights` 为等权文本权重，
   未针对本语料调优；`#154` 排序裁决所需的同语料实验仍在 `BLOCKED` 状态。

## 3. 结构化臂（D/E/F）— 图谱评测集

执行命令：

```bash
NEO4J_PASSWORD=*** python3 -m benchmarks.graph_ablation \
  --retrieval-artifact artifacts/benchmarks/retrieval-ablation-20261129/<run>/retrieval_metrics.json \
  --output-dir artifacts/benchmarks/graph-ablation-20261129
```

| 臂 | 样本 | 指标 | 值 | P50 | P95 |
|---|---|---|---|---|---|
| D Hybrid + SQL | 10 关系类 | hit_rate / recall | 1.0 / 1.0 | 3.0 ms | 5.3 ms |
| E Hybrid + 图检索 | 10 关系类 | hit_rate / recall | 1.0 / 1.0 | 5.2 ms | 26.4 ms |
| F Hybrid + 图检索 + 规则引擎 | 5 规则类 | 判定准确率 | 1.0 | 0.7 ms | 0.9 ms |

规则引擎附加指标：

| 指标 | 值 |
|---|---|
| 错误合规放行数量 | **0** |
| 错误拒绝数量 | **0** |
| UNKNOWN 判定准确率 | 1.0 |
| 合规标志正确率（历史参考量不得被当作合规裁决） | 1.0 |

### 3.1 两个结构化存储的一致性

两个臂使用**同一个实体链接器**、同一套关系类型白名单、同样的深度与结果上限，
因此比较的是存储引擎本身：

| 项 | 值 |
|---|---|
| 共同样本 | 10 |
| 事实集合完全一致 | 0 |
| 仅 SQL 命中 | 10 |
| 仅图谱命中 | 0 |
| 有共同事实 | 10 |

**结论：在这份已审批语料上，关系型存储（SQLite + 递归 CTE）回答同一批结构化问题的
质量不低于 Neo4j 属性图，命中集合是图谱的真超集，延迟约为图谱的一半。**
图数据库在这批数据上没有带来可度量的收益。

## 4. 图谱与本体指标

| 指标 | 值 | 口径 |
|---|---|---|
| Schema 校验通过率 | 1.0（717 实体 / 832 关系 0 问题） | `ontology/validator.py` |
| 实体类型分布 | Document 209、DocumentChunk 212、Ingredient 127、RegulationClause 82、RestrictionRule 82、Regulation 2、ProductCategory 2、Market 1 | 真实语料 |
| 关系类型分布 | HAS_CHUNK 212、APPLIES_TO 247、REGULATED_BY 127、BELONGS_TO 82、SUPPORTED_BY 82、DERIVED_FROM 82 | 真实语料 |
| Provenance 覆盖率 | 1.0 | 每条事实都有 source_id/doc_id/content_hash |
| 已审核事实占比 | 1.0 | 全部 `REVIEWED` |
| 实体链接准确率 | 1.0（6 条链接类用例） | 含 1 条歧义拒绝合并用例 |
| 实体错误合并数量 | 0 | 同名记录（CI 42090 等）保持为独立实体 |
| 事实抽取 P/R/F1 | 1.0 / 1.0 / 1.0 | 抽取是语料字节的确定性函数，"正确"= 事实存在于已审批来源且带溯源 |
| 增量更新正确性 | `null` | 本次为全量构建；增量路径由过期事实与权限传播契约测试覆盖，**没有**真实增量运行的度量 |
| 图检索 Recall@10 | 1.0 | 10 条关系类用例 |
| 图检索 MRR / NDCG@10 | 0.608 / 0.622 | 同上 |
| 图检索 Path Recall | 1.0 | 同上 |
| 实体级证据召回率 | 1.0 | 同上 |
| 结果完整性声明率 | 1.0 | 截断时声明 `TRUNCATED` |
| 图检索延迟 P50 / P95 / P99 | 6.5 ms / 33.5 ms / 40.6 ms | 图谱评测集全量 31 条；首次请求前先编译 Cypher 计划 |

## 5. 安全与可靠性

| 检查 | 结果 |
|---|---|
| 授权契约检查 | 10/10 通过 |
| Cypher 注入（载荷作为参数绑定，图谱行数不变） | 通过 |
| 图数据库不可用 → 显式降级且不产生事实 | 通过 |
| epoch 不一致 → 拒绝服务 | 通过 |
| 未审核事实不进入检索 | 通过（遍历查询谓词） |
| 遍历深度超限被拒绝 | 通过 |
| 多来源事实并存、不覆盖 | 通过 |
| 截断声明完整性 | 通过 |
| 图谱关闭时主链路不变 | 通过（`graph.enabled = false` + 拓扑路径默认关闭） |
| 二次授权校验 | 通过（公开可见 / 受限拒绝） |

## 6. 业务收益门禁核对

| 门禁（建议值） | 实测 | 判定 |
|---|---|---|
| 多跳及关系型问题准确率较原有 RAG 提升 ≥ 10 个百分点 | 原有 RAG 在同一批结构化问题上**没有**可比基线（该问题形态在原有链路上不可表达）；新增臂 hit_rate = 1.0 | **无法比较**，不判定为通过 |
| 普通问答准确率下降 ≤ 2 个百分点 | 图谱关闭时主链路逐位不变；开启后仅在路由判定为图谱问题时才走图谱路 | 满足 |
| 图谱增强路径额外 P95 ≤ 500 ms | 图路径 P95 = 26.4 ms（结构化评测集）/ 33.5 ms（图谱评测集） | 满足 |
| 普通非图谱查询不承担明显额外开销 | 图谱路径按请求启用，默认关闭；路由失败的查询不进入图路 | 满足 |
| 所有正式图谱事实具有可核验来源 | provenance 覆盖率 1.0 | 满足 |
| 已审核确定性法规测试集未出现错误合规放行 | 0 | 满足 |
| 图谱关闭时原有主链路回归测试通过 | 3837 项测试通过 | 满足 |

**图谱相较 SQL 的收益门禁未通过**（质量相同、延迟更高、命中更少）。按
[ADR-002](../decisions/ADR-002-knowledge-graph.md) 的停止条件，
图谱能力**保留最小验证实现并默认关闭**，不继续扩大建设范围。

## 7. 未完成与阻塞

| 项 | 状态 | 阻塞原因 |
|---|---|---|
| 产品/配方/供应商维度的事实 | `PENDING` | 没有可授权的真实产品或配方数据；不得用合成数据冒充 |
| 跨市场限制差异 | `PENDING` | 已审批语料只有一个市场（中国境内） |
| 图谱评测集的人工签署 | `PENDING` | 31 条全部为机械推导的 `PENDING_HUMAN_REVIEW`，工作包见下 |
| 100 条专项评测集 | `PENDING` | 依赖人工审核签署，未开始扩充 |
| 端到端答案质量（RAGAS、拒答率） | `PENDING` | RAGAS 依赖未获安全准入；需模型凭据 |
| 工业模式下的图谱能力 | `PENDING` | 未纳入工业发布合同 |
| 生产拓扑下的延迟与成本 | `PENDING` | 需要真实部署环境 |
| 图谱对普通问答的收益 | `PENDING` | 缺少产品/配方维度数据，无法构造可比较的问题 |

## 8. 人工审核工作包

工作包位置：`tests/evaluation/graph_eval/`

| 文件 | 内容 |
|---|---|
| `graph_eval_v1.jsonl` | 31 条评测用例，字段与生成方式见下 |
| `README.md` | 数据字典、判定口径、签署流程 |
| `review_workpackage.jsonl` | 逐条待审清单（含证据引用与预期判定） |
| `REVIEW_TEMPLATE.csv` | 人工签署表：审核人、日期、决定、修改意见 |

用例字段：

| 字段 | 含义 |
|---|---|
| `sample_id` | 稳定标识，如 `GE-HOPN-003` |
| `category` | `entity_linking` / `single_hop` / `multi_hop` / `rule_check` / `permission_version_failure` |
| `question` | 问题文本 |
| `expected` | 预期实体、关系路径、条款引用或规则判定状态 |
| `evidence` | 可核验来源：`doc_id`、`chunk_id`、`content_hash`、`source_id`、官方 URL |
| `derivation` | `DERIVED_FROM_CORPUS` 或 `SYNTHETIC_FIXTURE` |
| `review_status` | 当前全部为 `PENDING_HUMAN_REVIEW` |
| `reviewer` / `reviewed_at` | 签署人与签署时间，**当前为空** |

审核要求：

1. 每条用例必须核对 `evidence` 中的 `content_hash` 与语料文件一致；
2. 法规类、含数值判定的用例必须由人工核对条款与数值；
3. `SYNTHETIC_FIXTURE` 用例只验证工程机制，不得作为业务质量证据；
4. 签署后需同时更新 `review_status`、`reviewer`、`reviewed_at`；
5. **在签署完成前，本评测集的结论只能表述为「工程机制验证」，不能表述为
   「已审核的业务质量证据」。**

## 9. 复现命令汇总

```bash
# 0) 依赖（真实服务）
docker run -d --name beauty-es -p 9200:9200 \
  -e discovery.type=single-node -e xpack.security.enabled=true \
  -e ELASTIC_PASSWORD=*** \
  docker.elastic.co/elasticsearch/elasticsearch:8.11.0
# Neo4j 5.26.0、Qdrant 1.16.2、BGE 权重、Redis 7

# 1) 索引已审批语料（ES + Qdrant，实验隔离命名）
python3 scripts/corpus/index_real_corpus_v1_es.py --profile experiment \
  --index cosmetics_docs_exp_v3_approved --staging-unapproved
python3 scripts/corpus/index_approved_dense_experiment.py \
  --chunks corpus/real_v1/chunks.jsonl --write \
  --confirm-collection rag_text_exp_<fresh-name>

# 2) 构建并封存图谱
python3 -m offline.graph_ingestion --corpus ./corpus/real_v1 \
  --graph-version graph-real-v1 --write --seal

# 3) 检索臂 A/B/C
python3 -m benchmarks.retrieval_benchmark --executor real --allow-dirty \
  --configs bm25,dense,hybrid_rrf \
  --dataset tests/evaluation/golden_set_v1/reviewed/annotations_v1_reviewed.jsonl \
  --top-k 10 --require-contract --require-integrity --require-results \
  --output-dir artifacts/benchmarks/retrieval-ablation-<run-id>

# 4) 图谱与规则评测
python3 -m benchmarks.graph_retrieval \
  --dataset tests/evaluation/graph_eval/graph_eval_v1.jsonl \
  --output-dir artifacts/benchmarks/graph-eval-<run-id>

# 5) 消融实验
python3 -m benchmarks.graph_ablation \
  --retrieval-artifact artifacts/benchmarks/retrieval-ablation-<run-id>/<run>/retrieval_metrics.json \
  --output-dir artifacts/benchmarks/graph-ablation-<run-id>

# 6) 重新生成图谱评测集（确定性）
python3 scripts/eval/build_graph_eval_set.py
```

产物目录：

- `artifacts/benchmarks/retrieval-ablation-20261129/` — 检索臂产物
- `artifacts/benchmarks/graph-eval-20261129/` — 图谱与规则评测产物
- `artifacts/benchmarks/graph-ablation-20261129/` — 消融实验产物
