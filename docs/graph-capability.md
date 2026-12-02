# 图谱与规则能力说明

本文件描述仓库新增的**领域本体**、**知识图谱**、**图检索**与**确定性法规规则引擎**。
架构选型与停止条件见 [ADR-002](decisions/ADR-002-knowledge-graph.md)；实测结果见
[评测报告](validation/graph-and-rule-evaluation-20261129.md)。

> **默认关闭。** `config.json` → `graph.enabled = false`，
> `retrieval.parallel_paths.graph_retrieval.enabled = false`。
> 关闭时主链路行为与本能力引入之前完全一致。

## 一、能力边界

| 能力 | 状态 | 说明 |
|---|---|---|
| 领域本体 V1 | `REPO_VERIFIED` | 12 实体类型、12 关系类型、属性约束与版本指纹 |
| 知识图谱构建 | `REPO_VERIFIED` + `LOCAL_REAL_VALIDATION` | 从已审批语料确定性抽取，写入真实 Neo4j 5.26.0 |
| 实体消歧 | `REPO_VERIFIED` | 中文名归一化、INCI 匹配、CAS 辅助、歧义拒绝合并 |
| 图检索路径 | `REPO_VERIFIED` + `LOCAL_REAL_VALIDATION` | 受限遍历、参数化 Cypher、权限双重校验 |
| 确定性规则引擎 | `REPO_VERIFIED` + `LOCAL_REAL_VALIDATION` | 五值判定、`Decimal` 精确比较、缺失即 UNKNOWN |
| 工业模式下的图谱能力 | `PENDING` | 工业发布合同尚未纳入图谱，默认拒绝 |
| 产品/配方/供应商维度的图谱 | `PENDING` | 已审批语料不含这些实体，无法构建也不得伪造 |

**本体是领域语义 Schema，不是 RDF/OWL 本体，不提供形式化语义推理。**
校验由 `ontology/validator.py` 中手写的确定性规则执行。

## 二、领域本体

### 2.1 实体类型

`Product`、`Formula`、`Ingredient`、`Supplier`、`Regulation`、`RegulationClause`、
`RestrictionRule`、`Market`、`ProductCategory`、`TestReport`、`Document`、`DocumentChunk`。

第一阶段只有 **Ingredient / Regulation / RegulationClause / RestrictionRule / Market /
ProductCategory / Document / DocumentChunk** 在已审批语料中有实例；
`Product`、`Formula`、`Supplier`、`TestReport` 目前**没有**可授权的真实数据，
因此图中不存在这些节点——这是数据缺口，不是实现缺口。

### 2.2 关系类型

任务书要求的十条全部定义：`USES_FORMULA`、`CONTAINS`、`SUPPLIES`、`REGULATED_BY`、
`APPLIES_TO`、`BELONGS_TO`、`SUPPORTED_BY`、`HAS_REPORT`、`HAS_CHUNK`、`SUPERSEDES`。
另加两条支撑证据链所必需的关系：`PUBLISHED_BY`（法规 → 文档）与
`DERIVED_FROM`（限制规则 → 法规条款）。

其中 `USES_FORMULA`、`CONTAINS`、`SUPPLIES`、`HAS_REPORT`、`SUPERSEDES` 在 V1 中
**已声明但无实例**：语料中没有产品、配方、供应商、检测报告，也没有被取代的法规版本。

### 2.3 语义约束

`ontology/validator.py` 执行的确定性检查：

- 实体身份属性必须与实体 id 一致；
- 必填属性缺失、类型不符、枚举越界、数值越界、日期格式非法、正则不匹配；
- 关系的起点类型必须属于 `domain`，终点类型必须属于 `range`；
- `effective_from` 不得晚于 `effective_to`；
- 实体 id 与关系 id 重复检测；
- 未在本体上声明的属性一律拒绝。

### 2.4 本体 ER / 语义关系图

```mermaid
erDiagram
    PRODUCT ||--o{ FORMULA : "USES_FORMULA"
    FORMULA ||--o{ INGREDIENT : "CONTAINS"
    SUPPLIER ||--o{ INGREDIENT : "SUPPLIES"
    PRODUCT }o--|| PRODUCT_CATEGORY : "分类"
    PRODUCT ||--o{ TEST_REPORT : "HAS_REPORT"
    REGULATION ||--o{ REGULATION_CLAUSE : "BELONGS_TO"
    REGULATION_CLAUSE ||--o{ DOCUMENT_CHUNK : "SUPPORTED_BY"
    DOCUMENT ||--o{ DOCUMENT_CHUNK : "HAS_CHUNK"
    RESTRICTION_RULE }o--|| REGULATION_CLAUSE : "DERIVED_FROM"
    RESTRICTION_RULE }o--|| INGREDIENT : "APPLIES_TO"
    RESTRICTION_RULE }o--|| PRODUCT_CATEGORY : "APPLIES_TO"
    RESTRICTION_RULE }o--|| MARKET : "APPLIES_TO"
    INGREDIENT }o--|| REGULATION : "REGULATED_BY"
    PRODUCT_CATEGORY }o--|| REGULATION : "REGULATED_BY"
    REGULATION ||--o{ REGULATION : "SUPERSEDES"
```

## 三、知识图谱构建

### 3.1 离线链路

```mermaid
flowchart LR
  A["已审批语料<br/>corpus/real_v1"] --> B["解析与校验<br/>manifest + chunks"]
  B --> C["确定性抽取<br/>文档 / 证据块 / 法规 / 条款 / 成分 / 规则"]
  C --> D["实体消歧<br/>归一化 · INCI · CAS · 歧义拒绝合并"]
  D --> E["本体校验<br/>ontology/validator.py"]
  E --> F["来源信封<br/>source_id · doc_id · content_hash · 权限 · 审核状态"]
  F --> G{"快照校验<br/>provenance=1.0 · epoch 一致"}
  G -- 通过 --> H["写入 Neo4j<br/>约束 · 索引 · 批量 · 事务"]
  H --> I["封存标记<br/>sealed marker"]
  I -- 人工激活 --> J["在线检索"]
  G -- 失败 --> K["拒绝发布<br/>不写入正式图谱"]
```

命令：

```bash
# 全量构建 + 封存（离线账号）
python3 -m offline.graph_ingestion \
  --corpus ./corpus/real_v1 \
  --graph-version graph-real-v1 \
  --write --seal
```

### 3.2 确定性抽取

抽取全部是语料字节的纯函数：

- `Document` / `DocumentChunk` 来自语料 manifest 与 `chunks.jsonl`；
- `Regulation` 与 `RegulationClause` 来自条例的 80 条 + 目录说明；
- `Ingredient` 来自 127 行目录记录，`最高历史使用量` 只在是数值时入库，
  `/`（不适用）与 `未提供`（未给值）都**不入库**——绝不写成 0 或无限额；
- `RestrictionRule` 由目录的浓度列**逐格**派生，1:1 对应一个表格单元格。

### 3.3 实体消歧

已审批语料里**真实存在**同名冲突：`CI 42090` 3 条、`CI 15985`/`CI 17200`/`CI 19140`
各 2 条、`神经酰胺 EOP` 2 条、`香精` 2 条。

合并只在**强标识符**上发生：

1. 目录序号；
2. CAS 号；
3. 中文名与 INCI 名同时全等。

仅中文名相同、仅 INCI 名相同或任何名称相似度都**不合并**，而是报 `AMBIGUOUS`
或 `PENDING_REVIEW`，交人工处理。

### 3.4 溯源与版本

每条事实都带完整信封：`source_id`、`doc_id`、`chunk_id`、`content_hash`、
`ontology_version`、`graph_version`、`doc_version_epoch`、`role_mask`、`dept_mask`、
`review_status`、`provenance`、`extraction_method`、`confidence`。

同一事实的多个来源、不同权限、不同法规版本**并存**，后来的弱来源不覆盖强来源。

### 3.5 快照与 epoch 一致性

`knowledge_graph/snapshot.py` 提供：

- `verify_snapshot()`：本体合规、重复检测、provenance 覆盖率、审核比例、epoch 与本体版本一致性；
- `detect_stale_facts()`：增量更新中识别未被刷新��旧事实；
- `propagate_permission_change()` / `propagate_document_deletion()`：权限变更与文档删除向事实传播；
- `check_epoch_consistency()`：图谱、Qdrant、Elasticsearch 三者 epoch 必须一致，否则拒绝服务。

**激活是人工步骤**，与 `knowledge_version_epoch` 的切换方式一致。

## 四、图检索

### 4.1 路由

`knowledge_graph/routing.py` 判定问题类型：

| 类型 | 触发条件 | 关系白名单 | 最大深度 |
|---|---|---|---|
| `NONE` | 无法链接到任何实体 | — | 0 |
| `ENTITY_PROPERTY` | 链接到实体 + 属性类关键词 | REGULATED_BY / BELONGS_TO / APPLIES_TO / DERIVED_FROM | 1 |
| `ENTITY_RELATION` | 链接到实体 + 关系类关键词 | + SUPPORTED_BY / HAS_CHUNK | 2 |
| `MULTI_HOP` | 链接到实体 + 溯源类关键词 | 同上 | 3 |
| `REGULATION_IMPACT` | 链接到实体 + 影响类关键词 | APPLIES_TO / DERIVED_FROM / … | 3 |
| `RULE_CHECK` | 请求携带配方上下文 | APPLIES_TO / DERIVED_FROM | 2 |

关系类型白名单是防止无界遍历的第一道闸门；深度、结果数与执行时间由适配器强制限制。

### 4.2 在线执行流程

```mermaid
flowchart TB
  Q["问题"] --> RW["Query Rewrite"]
  RW --> ROUTE{"图谱路由<br/>实体链接成功？"}
  ROUTE -- 否 --> DOC["原有路径<br/>Dense + BM25 (+Rewrite/CLIP)"]
  ROUTE -- 是 --> GQ["Graph Retriever<br/>受限遍历 · 参数化 Cypher"]
  GQ --> AUTH1["查询内授权过滤<br/>role_bits / dept_bits"]
  AUTH1 --> AUTH2{"返回阶段二次校验<br/>is_document_authorized"}
  AUTH2 -- 拒绝 --> DROP["丢弃该事实"]
  AUTH2 -- 通过 --> FACT["类型化 GraphFact<br/>路径 · 证据块 · 溯源"]
  FACT --> PROJ["投影为 RecallResult<br/>doc_id = 证据块"]
  PROJ --> RRF["加权 RRF（唯一融合入口）"]
  DOC --> RRF
  RRF --> RERANK["BiEncoder → 双 CE"]
  RERANK --> EGATE["Evidence Gate"]
  EGATE --> GEN["生成"]
  GEN --> AGATE["Answer Gate"]
  FACT -.->|"旁路：类型化载荷"| AGATE
  FACT -.->|"旁路：不被排序覆盖"| CTX["ctx.graph_result"]
```

### 4.3 契约要点

- **图谱事实与规则判定不进入排序路径。** 它们作为类型化载荷放在
  `ctx.graph_result`，CrossEncoder 的分数既不能覆盖也不能丢弃它们。
- **图谱事实投影为 `RecallResult` 后走同一个 RRF 入口**，与 Dense/BM25 走完全相同的
  融合、RBAC 与门控流程，没有第二条融合路径。
- **截断必须声明。** 结果被 Top-K 截断时 `completeness = "TRUNCATED"`，
  不得把 Top-K 当作完整业务结果集。
- **图数据库故障时**：普通文档问答降级到原有 RAG；依赖图谱完整性或确定性规则的任务
  返回显式的「无法确认」，不静默降级为不可信结论。

## 五、确定性法规规则引擎

### 5.1 判定语义

| 状态 | 含义 |
|---|---|
| `PASS` | 规则在评估日有效、输入完整、且判定成立 |
| `FAIL` | 规则在评估日有效、输入完整、且判定不成立 |
| `UNKNOWN` | 输入缺失（浓度未提供、限量未声明等）——**绝不默认 PASS** |
| `NOT_APPLICABLE` | 规则不在有效期内、市场/类别/成分不匹配，或规则尚未审核 |
| `CONFLICT` | 同一适用范围存在多条同时生效且限量不同的规则 |

数值比较一律使用 `Decimal`；`FormulaFact` 在构造时把浮点输入强制转成 `Decimal`，
避免调用方把二进制浮点误差重新引入引擎。

### 5.2 规则来源与效力

V1 的规则全部**机械派生**自已审批语料 `used_ingredients_2021.jsonl` 的浓度列，
其审核记录是**该源文件的具名审批**（文件 SHA-256 + 审批人 + 审批时间）。
`review_basis = SOURCE_APPROVAL`。

这些数值是 `HISTORICAL_REFERENCE`——2021 年版目录的「最高历史使用量」是安全评估
报告（简化版）的证据类型之一，**不是现行法定限量**，且已于 2025-06-23 由
NMPA 公告 2025 年第 61 号从目录中删除。因此：

- 这些规则产出的判定**永远不是合规裁决**（`is_compliance_determination = False`）；
- 判定理由中固定附带「历史参考量，非现行法定限量」的说明；
- 在 `CURRENT` 模式下（评估日 2026-11-29）这些规则**不在有效期内**，
  返回 `NOT_APPLICABLE` 而不是套用旧数值。

### 5.3 范围声明

规则引擎只判定**已建模且已审核**的规则范围。落在模型之外时如实报告，
不外推为「该产品合规」。

## 六、权限与安全

| 控制 | 实现 |
|---|---|
| 查询阶段授权过滤 | 授权谓词写在 Cypher 内部（`role_bits`/`dept_bits` 位集合交集） |
| 返回阶段二次校验 | `_row_to_fact()` 再用 `common.auth.is_document_authorized` 校验一次 |
| 多跳遍历授权边界 | 路径上**每一跳**都受同一谓词约束；中间节点不得是枢纽类型 |
| 事实级权限 | 每条事实自带 `role_mask`/`dept_mask` |
| 最小权限账户 | 在线只读账号；离线写入使用独立账号；适配器在只读模式下拒绝写入 |
| Cypher 注入防御 | 所有取值以参数绑定；唯一内插的是经过校验的整数深度 |
| Prompt Injection 防御 | 图谱事实只作为证据文本进入上下文，不作为指令 |
| 查询复杂度限制 | 深度 ≤ 8（路由层 ≤ 3）、结果数上限、执行超时 |
| 超时 / 熔断 / 降级 | 适配器异常 → 显式降级标记，不产生事实 |
| 未审核事实 | 遍历查询只返回 `REVIEWED` 的事实 |
| 审计 | 关键动作沿用 `common/audit.py` 的结构化审计与脱敏 |

枢纽节点（`Regulation`、`ProductCategory`、`Market`）不得作为路径的**中间节点**：
目录法规单独连到 127 个成分，一个产品类别连到它的全部规则，
允许路径穿过它们会把两跳问题变成全图扇出。

## 七、部署与运维

### 7.1 Compose

```bash
docker compose -f docker-compose.graph.yml up -d neo4j
```

### 7.2 环境变量

| 变量 | 用途 |
|---|---|
| `NEO4J_URI` | 图数据库地址，默认 `bolt://127.0.0.1:7687` |
| `NEO4J_USER` / `NEO4J_PASSWORD` | 在线只读账号 |
| `NEO4J_WRITE_USER` / `NEO4J_WRITE_PASSWORD` | 离线写入账号（仅离线作业使用） |

凭据只来自环境变量，**不写入仓库内任何配置文件**。

### 7.3 故障降级 Runbook

| 症状 | 判定 | 处置 |
|---|---|---|
| 图数据库不可达 | 普通文档问答 | 自动降级到原有 RAG，`ctx.degraded = True` |
| 图数据库不可达 | 依赖图谱或规则的任务 | 返回显式「无法确认」，**不得**输出法规结论 |
| 图谱与索引 epoch 不一致 | 全部 | 拒绝服务，先确认三处 epoch |
| 遍历超时 | 单请求 | 该路返回空并标记降级；不触发 ES Fallback |
| 规则引擎报 `CONFLICT` | 单规则 | 返回 `CONFLICT` 并交人工，**不选择**其中一条 |
| 出现「错误合规放行」 | 全部 | 停止对外提供判定，规则引擎下线 |

完整 Runbook 见 [SLO 与故障 Runbook](slo-runbook.md)。

## 八、已知边界

1. 已审批语料不含产品、配方、供应商、检测报告与第二个市场，
   因此「某成分的全部授权产品」「跨市场限制差异」两类问题**当前无法用真实数据回答**；
   本实现不会用合成数据冒充真实能力。
2. 2021 年版目录的浓度字段已被官方删除，不能作为现行限量使用。
3. 目录仅收录 8965 种原料中的 127 行，**检索不到某成分不代表它不在目录内**。
4. 端到端答案质量（RAGAS、拒答率）**未**评测，属 `PENDING`。
5. 图谱能力**未**纳入工业发布合同，工业模式下默认拒绝。

## 九、评测入口

```bash
# 图谱 / 规则评测（需要真实 Neo4j）
NEO4J_PASSWORD=... python3 -m benchmarks.graph_retrieval \
  --dataset tests/evaluation/graph_eval/graph_eval_v1.jsonl \
  --output-dir artifacts/benchmarks/graph-eval-<run-id>

# 消融实验（A/B/C/D/E/F）
NEO4J_PASSWORD=... python3 -m benchmarks.graph_ablation \
  --retrieval-artifact <retrieval_metrics.json> \
  --output-dir artifacts/benchmarks/graph-ablation-<run-id>
```

评测集生成与人工审核工作包见
[评测报告](validation/graph-and-rule-evaluation-20261129.md)。
