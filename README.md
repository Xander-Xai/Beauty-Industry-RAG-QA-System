<div align="center">

# Beauty Industry RAG QA System

**化妆品行业多模态 RAG 知识问答系统**

*Evidence-grounded, RBAC-enforced, version-sealed multimodal RAG reference implementation for cosmetics regulation, ingredients, and product knowledge.*

[![CI](https://github.com/Xander-Xai/Beauty-Industry-RAG-QA-System/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Xander-Xai/Beauty-Industry-RAG-QA-System/actions/workflows/ci.yml)
[![Lint](https://github.com/Xander-Xai/Beauty-Industry-RAG-QA-System/actions/workflows/lint.yml/badge.svg?branch=main)](https://github.com/Xander-Xai/Beauty-Industry-RAG-QA-System/actions/workflows/lint.yml)
[![Security](https://github.com/Xander-Xai/Beauty-Industry-RAG-QA-System/actions/workflows/security.yml/badge.svg?branch=main)](https://github.com/Xander-Xai/Beauty-Industry-RAG-QA-System/actions/workflows/security.yml)
[![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)](Dockerfile)
[![Node 20](https://img.shields.io/badge/Node.js-20-339933?logo=node.js&logoColor=white)](frontend/)
[![Release](https://img.shields.io/github/v/release/Xander-Xai/Beauty-Industry-RAG-QA-System)](https://github.com/Xander-Xai/Beauty-Industry-RAG-QA-System/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

[**Quick Start**](#quick-start) · [**架构**](#架构) · [**核心能力**](#核心能力) · [**证据与评测**](#证据与评测) · [**仓库治理与安全**](#仓库治理与安全) · [**合成数据演示**](docs/demo/README.md) · [**文档中心**](docs/README.md)

</div>

---

## 项目定位

化妆品法规、成分限制与产品资料高度分散在 PDF、表格和图片中。本项目是一个面向工程审查与复现的**公开 RAG 参考实现**，围绕四条硬约束组织在线与离线链路：

- **Evidence-Grounded & Fail-Closed：** 回答必须绑定当前授权检索证据；生成前经 Evidence Gate、生成后经 Answer Gate 校验，证据不足或法规一致性偏低时拒答。
- **Permission & Epoch Isolation：** 以 `uint32` 位掩码 RBAC 区分角色/部门，以不可变 `knowledge_version_epoch` 绑定双索引版本；Query Rewrite 先于共享缓存读写。
- **Single Canonical Runtime：** 以根目录 [`app.py`](app.py) 入口的 **FastAPI 模块化单体**为唯一默认在线链路，避免重复 Agent 框架或多套默认拓扑。
- **Honest Evidence Boundaries：** 严格区分代码/单测（`REPO_VERIFIED`）、单机真实依赖验证（`LOCAL_REAL_VALIDATION`）、设计目标（`DESIGN_TARGET`）与未验证项（`PENDING` / `NOT_RUN`）。

> **非声明边界：** 本仓库不代表任何组织的官方产品，不附带私有业务语料、真实客户数据、模型权重或生产凭据；代码实现与 CI 通过不等同于生产部署验收。详见 [DATA_PROVENANCE.md](DATA_PROVENANCE.md) 与 [evidence-map.md](docs/evidence-map.md)。

| 维度 | 是什么（Current Scope） | 不是什么（Explicit Non-Claims） |
|---|---|---|
| **在线架构** | FastAPI 模块化单体 + Qdrant / Elasticsearch / Redis（`app.py`） | 非生产集群、非默认微服务编排、不含重复 Agent Runtime |
| **检索与重排** | 动态 2–4 路召回、加权 RRF、BiEncoder、双 CrossEncoder 接线与契约 | 非已验证的 Dense/Hybrid/CE 线上最优链路（见 `#18` / `#154`） |
| **安全与合规** | RS256、位掩码 RBAC、检索侧注入签名扫描、时间受限 CVE waiver | 非 SOC 2 / ISO 27001 认证、非 prompt-injection 免疫证明 |
| **评测与演示** | 确定性单测、Real Corpus V1 BM25 实跑证据、合成数据 UI 演示 | 非 RAGAS 质量分、非真实 GPU 拓扑吞吐、非浏览器 UAT 验收 |

---

## 架构

以下为当前 canonical 在线与离线主链路的高层视图；详细状态边界、缓存键契约与架构冻结决定以唯一的[架构事实基线](docs/architecture-baseline.md)为准。

```mermaid
flowchart TB
  FE["React 前端"] --> API["FastAPI 模块化单体 (app.py)"]
  API --> AUTH["RS256 身份 + 当前 RBAC 校验"]
  AUTH --> RW["Query Rewrite"]
  RW --> CACHE["owner / 权限 / epoch 绑定缓存"]
  CACHE -->|miss / bypass| RET["动态 2-4 路召回: BGE / BM25 / Rewrite / CLIP"]
  RET --> FILTER["RBAC 复核 + 加权 RRF 融合"]
  FILTER --> RANK["BiEncoder + 双 CrossEncoder"]
  RANK --> SCAN["检索侧注入签名扫描"]
  SCAN --> EG["Evidence Gate (fail-closed)"]
  EG --> GEN["配置模型端点"]
  GEN --> AG["Answer Gate (fail-closed)"]
  AG --> RESP["答案 / 引用 / 审计字段"]

  SRC["PDF / Office / 文本 / 图片"] --> ING["离线解析 / OCR / 切分 / 向量化"]
  ING --> Q[("Qdrant")]
  ING --> ES[("Elasticsearch / BM25")]
  Q --> RET
  ES --> RET
  CACHE -.->|"会话与 L2 缓存"| REDIS[("Redis")]
  RESP -.->|"结构化审计"| REDIS

  EVAL["离线评测与复算工具"] --> RET
  EVAL --> ART["可复核证据包"]
  API -.->|"/api/metrics"| OBS["可选 Prometheus / OTLP"]
```

> Kubernetes 清单（`deploy/k8s/`）与微服务配置（`docker-compose.microservices.yml`）均为非 canonical 的可选/静态契约；Kubernetes 清单包含 `tests/deploy/test_k8s_manifests.py` 中的 **31 项静态检查**，不代表已有集群运行。

---

## 核心能力

| 领域 | 关键能力 | 核心入口 | 当前证据等级 |
|---|---|---|---|
| **多模态离线工程** | PDF/DOCX/XLSX/文本/图片解析、切分、文本/图像向量化、epoch 封存与来源审批门禁（`Source Trust Registry`） | `offline/` · `run_offline.py` | `REPO_VERIFIED`（真实 OCR/CLIP/Airflow `PENDING`） |
| **混合检索与重排** | 动态 2–4 路召回（BGE / BM25 / Rewrite / CLIP）、单一加权 RRF 入口、BiEncoder 宽召回与双 CrossEncoder 接线 | `retrieval/` · `router/` | BM25：`LOCAL_REAL_VALIDATION`；Dense/Hybrid：`n=27` 基线（非显著）；CE：`PENDING` |
| **知识图谱与法规规则（默认关闭）** | YAML 领域语义 schema（12 实体 / 12 关系，非 RDF/OWL）、Neo4j 717 节点 / 832 关系、精确 `Decimal` 五值规则引擎（`PASS`/`FAIL`/`UNKNOWN`/`NOT_APPLICABLE`/`CONFLICT`）；`graph.enabled` 与工业 profile 均默认关闭 | `ontology/` · `knowledge_graph/` · `rules/` · `retrieval/graph_retriever.py` | 工程机制验证（`requirements-graph.txt` 隔离；签署后实跑 `NOT_RUN`） |
| **证据与拒答门禁** | 生成前 Evidence Gate、生成后 Answer Gate、PR #198 检索侧字面量注入签名扫描（flag / downweight / quarantine / 可选 refuse，命中不写共享缓存） | `core/pipeline.py` · `retrieval/injection_scan.py` | `REPO_VERIFIED`（非注入免疫证明） |
| **权限与记忆隔离** | RS256 认证、`uint32` 位掩码 RBAC、Rewrite 后 owner/session/权限/epoch 绑定缓存、`RequestContext` 与 6 轮 `SessionState` | `auth/` · `cache/` · `core/pipeline_context.py` | `REPO_VERIFIED` |
| **工业发布契约** | `industrial` fail-closed release profile、审定清单与 epoch/摘要/适用日期强绑定 | `common/release_contract.py` · `docker-compose.industrial.yml` | `REPO_VERIFIED`（生产验收 `PENDING`） |
| **可观测与运维** | `/api/health`、依赖感知 `/api/ready`、受认证 `/api/metrics`、Prometheus 告警规则与 Grafana 面板、可选 OTLP exporter | `api/` · `monitoring/` | `REPO_VERIFIED`（实时栈与 OTLP 导出验证 `PENDING`） |
| **评测与治理守卫** | 检索/答案/配对评测 harness、离线证据复算、仓库一致性守卫、公开边界守卫、branch protection 校验脚本 | `benchmarks/` · `scripts/` | `REPO_VERIFIED` |

---

## 证据与评测

### 当前证据分级总览

| 证据层 | 当前边界 | 详情入口 |
|---|---|---|
| **`REPO_VERIFIED`** | 模块化单体、检索/重排契约、Evidence/Answer Gate、RBAC、记忆/缓存隔离、注入扫描、工业 release admission、评测工具与静态守卫 | [evidence-map.md](docs/evidence-map.md) |
| **`LOCAL_REAL_VALIDATION`** | 单机真实依赖验证：Real Corpus V1 BM25（ES 8.11.0，n=27）、本地 BGE + Qdrant A/B/C 基线（n=27，非统计显著）及有限的 Redis / Qdrant / Elasticsearch / Neo4j 5.26.0 单机校验 | [real-v1-approved-bm25-run.md](docs/validation/real-v1-approved-bm25-run.md) · [graph-and-rule-evaluation-20261129.md](docs/validation/graph-and-rule-evaluation-20261129.md) |
| **`PENDING` / `NOT_RUN`** | CrossEncoder 单/双路消融、图谱评测集签署后（`da19db46…`）实跑、RAGAS 真实评测、真实 BGE/CLIP/PaddleOCR/Airflow、4B/14B GPU 拓扑、浏览器 E2E、Kubernetes、性能与可观测端到端验证、工业生产验收 | [deferred-runtime-validation.md](docs/deferred-runtime-validation.md) |

### 已发布可复算基线：Real Corpus V1（BM25, n = 27）

基于 27 条具名签署样本、两份已审批来源与真实 Elasticsearch 8.11.0（`cosmetics_docs_exp_v3_approved`），以下为 `main` 已发布的 BM25 指标（原始证据：[real-v1-approved-bm25-evidence.json](docs/validation/evidence/real-v1-approved-bm25-evidence.json)），支持离线逐样本复算：

```bash
python3 scripts/validation/verify_benchmark_evidence.py
```

| Tokenizer 臂 | Hit@1 | Hit@3 | Hit@10 | Recall@10 | MRR@10 | NDCG@10 |
|---|---:|---:|---:|---:|---:|---:|
| `approved_standard` | 0.3333 | 0.4074 | 0.7037 | 0.7037 | 0.4088 | 0.4698 |
| `ab_smartcn` | 0.2963 | 0.5556 | 0.9259 | 0.9259 | 0.4674 | 0.5771 |
| `ab_ik_smart` | 0.2963 | 0.4815 | 0.9630 | 0.9630 | 0.4620 | 0.5753 |

> **范围限制：** 仅代表指定数据（`n = 27`）、索引与环境下的 BM25 单臂结果；Dense / Hybrid / Rerank 质量与统计显著性结论仍为 `PENDING`。旧版 301 条数据集（`tests/evaluation/golden_set.jsonl`）缺少可归因的稳定文档身份（`0/301`），不能用于宣称检索指标（见 [#86](https://github.com/Xander-Xai/Beauty-Industry-RAG-QA-System/issues/86)）。
>
> **RAGAS 安全准入：** RAGAS evaluator 或凭据不可用时，`--require-ragas` 以非零状态退出且不生成质量报告；缺失结果不作为零分。未设置 `RAGAS_SECURITY_APPROVED=1` 时同样快速失败；可选依赖集 `requirements-ragas.txt` 当前未获安全准入（详见 [ragas-evaluation-guide.md](docs/ragas-evaluation-guide.md)）。
>
> **知识图谱与 A/B/C 检索基线（PR [#189](https://github.com/Xander-Xai/Beauty-Industry-RAG-QA-System/pull/189)，默认关闭）：** 同批 27 条人工签署金标下的真实单机依赖实测（本地 `BAAI/bge-base-zh-v1.5` 权重 + 真实 Qdrant）：BM25 `Recall@10 0.7037 / MRR@10 0.4088 / NDCG@10 0.4698`（与已发布 ES 运行一致，P50/P95 `17.9 / 29.9 ms`），Dense `0.9630 / 0.6725 / 0.7376`（`81.1 / 125.4 ms`），Hybrid RRF `0.8889 / 0.7253 / 0.7586`（`123.8 / 160.0 ms`）；`n=27` 不构成统计显著结论，CrossEncoder single/dual-CE 消融为 `NOT_RUN`。图谱 31 条评测集（16 条 `DERIVED_FROM_CORPUS` + 15 条 `SYNTHETIC_FIXTURE`）已由 `Xander-Xai` 签署为 `REVIEWED`（Issue `#190` 已关闭，签署提交 `26d3d29`）；当前提交的 evidence JSON 仍绑定签署前哈希 `03fc2d13…`，签署后重跑为 `NOT_RUN`，仅验证工程机制，不证明产品/配方/跨市场真实数据收益。详见 [graph-capability.md](docs/graph-capability.md)、[ADR-002](docs/decisions/ADR-002-knowledge-graph.md) 与 [graph-and-rule-evaluation-20261129.md](docs/validation/graph-and-rule-evaluation-20261129.md)。

---

## Quick Start

### 1. 代码与自动化检查（无需 GPU / 外部服务）

要求 **Python 3.11**（前端构建另需 **Node.js 20**）。`requirements-dev.txt` 统一提供本地与 CI 共用的 `pytest` / `ruff` 工具链，不会被生产 Dockerfile 安装：

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-dev.txt

python -m pytest tests/ -q
ruff check .
ruff format --check .
python scripts/check_repo_consistency.py
python scripts/check_public_repository_boundary.py
```

### 2. 本地 Docker Compose 服务栈

Docker Compose v2 启动 FastAPI 应用与 Redis、Qdrant、Elasticsearch、MinIO。注意：**Compose 本身不包含模型权重、已审批语料或用户身份**，完整问答还需配置模型端点、构建索引并签发认证 token：

```bash
cp .env.example .env
export SERVICE_AUTH_TOKEN="$(openssl rand -hex 32)"
export REDIS_PASSWORD="$(openssl rand -hex 32)"
export ELASTICSEARCH_PASSWORD="$(openssl rand -hex 32)"
export MINIO_ACCESS_KEY="$(openssl rand -hex 12)"
export MINIO_SECRET_KEY="$(openssl rand -hex 32)"

docker compose up -d --build
curl --fail http://127.0.0.1:8000/api/health
```

- OpenAPI 文档：<http://127.0.0.1:8000/docs>（健康检查仅反映应用/依赖可达性，不代表模型推理或 RAG 问答成功）。
- 问答接口：`POST /api/query`（需携带有效认证 token）：

```bash
curl --fail http://127.0.0.1:8000/api/query \
  -H "Authorization: Bearer ${ACCESS_TOKEN}" \
  -H "Content-Type: application/json" \
  --data '{"query":"如何核对某原料的适用法规？","session_id":"quick-start"}'
```

- 停止服务：`docker compose down`（保留命名卷；仅在确认丢弃本地数据时使用 `-v`）。

### 3. 合成数据 UI 演示（Synthetic Demo）

仓库附带可复现的**合成数据演示**：真实 React 前端对接 `docs/demo/mock_api.py` 夹具展示问答、引用与权限拒答交互。图中延迟、门禁分数与掩码均为**合成示例**，不构成真实 RAG 后端或生产证据。详见 [docs/demo/README.md](docs/demo/README.md)。

### 4. Industrial Profile（Fail-Closed 发布候选）

`docker-compose.industrial.yml` 不是更轻量的 Quick Start，而是 fail-closed 的发布候选配置：强制要求与 `knowledge_version_epoch`、内容哈希、权限与适用日期匹配的审定清单及外部模型服务。缺少真实审定语料、模型与运行验收前不得作为生产服务启用。详见 [docs/industrial-release-contract.md](docs/industrial-release-contract.md)。

---

## 仓库目录结构

```text
.
├── app.py                        # Canonical FastAPI 模块化单体入口
├── config.json / .env.example    # 运行时配置与环境变量模板
├── api/                          # HTTP 路由、鉴权中间件、健康/就绪/指标端点
├── core/                         # 在线 RAG pipeline、上下文与 run report
├── auth/                         # RS256 JWT、uint32 位掩码 RBAC、审计日志
├── cache/                        # owner/权限/epoch 绑定 Redis 会话与缓存
├── router/  rewrite/             # 查询复杂度路由与 Query Rewrite
├── retrieval/                    # 动态召回、加权 RRF、重排、注入签名扫描
├── models/                       # BGE / CLIP / LLM 客户端与适配器接口
├── offline/  run_offline.py      # 离线解析、OCR、切分、向量写入与来源审批
├── frontend/                     # React + Vite 前端（Node 20, npm ci）
├── monitoring/                   # Prometheus 告警、Grafana 面板、可选 OTLP
├── benchmarks/  artifacts/       # 评测执行器与可复核证据契约
├── scripts/                      # 守卫脚本、分支保护、安全审计与语料工具
├── tests/                        # 单元、契约、安全回归、评测集与 K8s 静态检查
├── deploy/  docker-compose*.yml  # Compose 主栈 / 工业 / 可观测 / 实验性配置
├── docs/                         # 架构基线、证据地图、ADR 与带日期验证快照
└── .github/                      # 8 项必过 CI/Lint/Security、Dependabot 与模板
```

> `api-gateway/`、`cache-service/`、`generation-service/`、`monitoring-service/`、`retrieval-service/`、`rewrite-service/` 与 `docker-compose.microservices.yml` 属于显式隔离的非 canonical 实验表面（不参与默认栈）。

---

## 仓库治理与安全

- **分支保护与 CI 门禁（`main`）：** `scripts/branch_protection.sh verify` 实时校验 **11/11** 项治理契约通过——强制走 PR、`strict=true`、管理员同样受约束、禁止 force push 与删除分支，并绑定 **8 项必过状态检查**（`Dockerfile 构建校验`、`前端构建校验`、`企业就绪配置校验`、`测试套件 (3.11)`、`评估确定性守卫`、`Ruff 检查`、`pip-audit 依赖漏洞扫描`、`敏感信息扫描`；`RAGAS evaluator smoke` 显式 opt-in 跳过）。详见 [docs/main-branch-governance.md](docs/main-branch-governance.md) 与 [docs/repository-metadata.md](docs/repository-metadata.md)。
- **依赖安全与 CVE 边界：**
  - `requirements.txt`（生产运行时）：PR #199 通过 fail-closed 的 `scripts/security/run_pip_audit.py` 对 `Pillow 13.0.0` 的 `CVE-2026-137940`（`ImageMath`）配置**时间受限 waiver**（`2027-01-10` 到期，若扫描路径出现 `ImageMath` 立即失败）。该 waiver 不是漏洞修复，扫描门禁未被削弱。
  - `requirements-ragas.txt`（可选、未准入）：2026-12-29 实时 Dependabot API 报告 5 项告警（2 high, 3 low），**全部位于该未准入可选依赖文件**，不会被生产镜像安装。
- **公开仓库边界：** 所有提交、PR 与生成物须通过 `scripts/check_public_repository_boundary.py` 及人工分类审查（仅允许 `PUBLIC_ENGINEERING` 内容；严禁凭据、私人职业材料与无授权语料）。
- **脆弱性报告：** 请通过 GitHub *Security → Report a vulnerability* 私密提交，详见 [SECURITY.md](SECURITY.md)。

---

## 文档中心

| 类别 | 推荐入口 |
|---|---|
| **快速上手与运维** | [用户指南](docs/user-guide.md) · [运维指南](docs/operations-guide.md) · [部署指南](docs/deployment-guide.md) · [上线前检查表](docs/pre-launch-checklist.md) · [SLO Runbook](docs/slo-runbook.md) |
| **架构与决策** | [架构基线](docs/architecture-baseline.md) · [术语表](GLOSSARY.md) · [ADR-001 存储治理](docs/decisions/ADR-001-single-host-storage-governance.md) · [ADR 0001 双轨边界](docs/adr/0001-dual-track-closeout-boundary.md) · [ADR 0002 合成溯源](docs/adr/0002-synthetic-fixture-inline-provenance.md) |
| **评测与验证** | [RAGAS 评测指南](docs/ragas-evaluation-guide.md) · [评测就绪度](docs/validation/rag-eval-readiness.md) · [BM25 正式运行](docs/validation/real-v1-approved-bm25-run.md) · [未执行验证索引](docs/deferred-runtime-validation.md) |
| **安全与治理** | [证据地图](docs/evidence-map.md) · [安全回归覆盖](docs/security-regression-coverage.md) · [分支治理](docs/main-branch-governance.md) · [分支保留清单](BRANCH_RETENTION_MANIFEST.md) · [仓库元数据](docs/repository-metadata.md) · [文档总索引](docs/README.md) |

> 成熟开源项目 README 参考来源与采用范围见 [docs/open-source-project-references-2026-11-25.md](docs/open-source-project-references-2026-11-25.md)。

---

## 贡献、版本与许可

- **参与贡献：** 请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md) 与 [SUPPORT.md](SUPPORT.md)，从最新 `main` 切短期分支并使用 PR 模板提交变更。
- **版本说明：** Runtime 版本由 `config.json` 的 `system.version` 管理，当前为 **`2.4.0`**；GitHub 最新正式 Release 为 **`v2.4.0`**。文档与治理更新不改变运行时/API 版本。详见 [CHANGELOG.md](CHANGELOG.md)。
- **开源许可：** [MIT](LICENSE)
