# 人工核验清单 — 数据来源与许可

**状态：待处理。本文件列出本仓库中许可来源或技术正确性无法由自动检查确认的材料。**

自动扫描能确认"某段文本不含密钥"或"某个文件被标注为合成"，但**不能**确认一段法规
表述在法律或技术意义上正确，也不能确认一段材料的再分发许可。以下条目必须由具备
资质的人判断。

完整的边界声明见 [`DATA_PROVENANCE.md`](../../DATA_PROVENANCE.md)。

---

## 1. 合成法规内容的技术正确性（最高优先级）

**问题**：仓库中的合成数据集以真实法规名称为引用来源，但配以虚构的成分浓度、
限量和标准号。这些内容用于驱动检索与门控链路，本身不是安全评估依据，但**具有被
误当作真实知识转述的风险**。

**为什么不能自动解决**：逐条比对需要监管机构或第三方标准原文，而这些原文的
再分发许可本身不明确。

### 1.1 本轮已处置：混合形态最重的一处

`data/mock_generator.py`（随仓库发布的源码）此前生成：

- 标题形如 `国家标准 - GB/T 4823-2019 化妆品相关标准`、`QB/T`、`NMPA`、`HFJB`、
  `EU`、`FDA`、`ASEAN` 的法规文档；
- 条款编号、标准版式（`1 范围` / `2 规范性引用文件` / `4 技术要求`）；
- **真实 INCI 名称 + 真实 CAS 编号 + 虚构限量**（烟酰胺 ≤5%、视黄醇 ≤0.3%、
  铅 ≤10 mg/kg、汞 ≤1 mg/kg …）。

单看一个生成的 `.txt`，它与真实技术标准不可区分。它是本仓库中"真实标识 +
虚构数值"耦合最紧、且**不在数据清单内**（因为它是 `.py`）的一处——此前的披露机制
（`DATA_MANIFEST.json` + sidecar）按数据扩展名枚举，扫不到生成器。

**已执行的处置**（改标识，不改数值）：

- 标准系列改为自造标识 `DEMO-STD-*` / `DEMO-GRP-*` / `DEMO-REQ-*` / `DEMO-ANN-*` /
  `DEMO-REG-*`，与 `docs/demo/synthetic_corpus.json` 使用同一套虚构系列；
- 原料改为 `DEMO-ACT-*` 编号，CAS 改为保留占位符 `000-00-0`，重量元素改为
  `DEMO-TRACE-*` 示踪物；
- 每个生成的 `.txt` 以合成声明开头；`metadata.jsonl` / `ingredients.jsonl` /
  `formulas.jsonl` 每条记录带 `data_class: "SYNTHETIC"` 与
  `carries_real_regulatory_claims: false`；输出目录旁写出 `DATA_PROVENANCE.md`；
- `scripts/check_public_repository_boundary.py` 新增第 6 项检查
  `fabricated_regulatory_authority_violations`，在 CI 中拒绝合成生成器源码中出现
  真实法规标识（单条即报错），以及"真实法规标识 + 限量数值"的组合（作用域限定为
  生成器类源码，见脚本内注释）；
- 披露只在**散文**（注释）里成立。以数据字段形式携带的标记（`"data_class":
  "SYNTHETIC"`）是被生成器写进产物的元数据，不能为同一条记录背书；
- `tests/test_mock_generator.py` 固定披露契约，`tests/test_check_public_repository_boundary.py`
  固定该检查的正例与反例，包含"跨行拆分"与"元数据伪装披露"两种绕过。

工程有效性未受影响：`tests/test_mock_generator.py` 原有 4 项结构断言全部保留并通过
（字段 `inci_name` 因改名为 `act_code` 而同步更新，结构键 `ingredient_id` /
`safety_info` / `role_mask` 未变）。

### 1.2 逐文件实测清单（混合形态到底在哪里）

下表由脚本对每个跟踪数据文件逐行统计得出，统计口径与
`DATA_MANIFEST.json` 的 `regulatory_shaped_fields` 一致：*"引用真实法规标识"*
指出现 `《…》` 或 `化妆品安全技术规范` / `化妆品监督管理条例` 等法规名；
*"含限量数值"*指出现 `≤X%` / `不超过 X%` / `X mg/kg` / `X ppm` 形态。

| 文件 | 记录数 | 引用真实法规 | 含限量 | 两者兼有 | 带法规形态的字段 |
|---|---:|---:|---:|---:|---|
| `tests/evaluation/golden_set.jsonl` | 301 | 110 | 116 | 51 | `question` `contexts[]` `answer` `ground_truth` |
| `tests/evaluation/golden_set_expanded.jsonl` | 301 | 104 | 111 | — | 同上 |
| `tests/evaluation/sample_golden_set.jsonl` | 5 | 1 | 1 | 1 | 同上 |
| `tests/evaluation/golden_set_v2/annotation_workpackage_v1.jsonl` | 70 | 12 | 35 | — | `question` `candidate_contexts[]` `source_ground_truth` |
| `offline/finetune_data.json` | 40 | 12 | 12 | 3 | `output` |
| `tests/evaluation/answer_eval_set.jsonl` | 12 | 2 | 0 | 0 | `question` `expected_behavior` `notes` |
| `tests/integration/testdata/queries.json` | 6 | 0 | 0 | 0 | 无 |
| `docs/demo/synthetic_corpus.json` | 2 文档 | 0 | 0 | 0 | 无（已改用 `DEMO-*` 虚构系列） |
| `tests/evaluation/golden_set_v2/annotations_v1.jsonl` | 0 | 0 | 0 | 0 | 无（空文件） |

黄金集内部分布（按字段出现次数，非互斥）：`contexts[]` 91 条法规名 / 182 条限量、
`ground_truth` 21 / 115、`answer` 14 / 78、`question` 10 / 5。

**关键约束**：`question` 是检索查询，`contexts` 是检索 ground truth。给这两个字段
加行内标识会直接进入检索文本，改变评测难度——这正是任务要求第 6 条禁止的。
因此行内标识只能是**新增的顶层字段**，不能改写任何现有文本字段。

### 1.3 是否存在真实使用者误读的实际路径

**存在一条，且不是夹具本身。** 逐条核查了所有读取方（`api/`、`app.py`、`core/`、
`retrieval/`、`offline/`、`frontend/src/` 对这些文件名的引用数为 **0**）：

| 路径 | 是否会把夹具文本送出仓库 | 判定 |
|---|---|---|
| FastAPI / 前端 / 知识库加载 | 否。`offline/source_discovery.py` 只从运维方指定的 source root 发现语料，从不扫描 `tests/` 或 `offline/` | 安全 |
| Demo（`docs/demo/mock_api.py` → 截图） | 是，但 `synthetic_corpus.json` 已是全虚构标识 + 行内 `_disclaimer`，且 `require_disclosures()` 在缺失标记时**直接中止渲染** | 已处置 |
| 检索基准产物 `artifacts/benchmarks/<run>/per_query_results.jsonl` | **是**。逐行写出夹具 `question` 原文 | **本轮已加标识**（每行；标识由 `--dataset` 在清单中的类别推导） |
| 检索基准产物 `metadata.json` | **是**。`corpus.correspondence.missing_examples` 最多带 3 × 120 字黄金段原文 | **本轮已加标识** |
| RAGAS 报告 `data/eval/reports/ragas_report_*.json` | **是**。`per_sample_scores` 带 `question` / `reference_answer` / `retrieved_contexts` | **本轮已加标识**（顶层；数据集不在清单中时为 `UNCLASSIFIED` 且不写声明） |
| `HUMAN_ANNOTATION_BACKLOG.md`（`audit_annotations.py` 生成） | 是，最多 60 条 `question` 截断文本 | **已处置**：文件自带类别与合成声明，见 1.6 |
| QLoRA 训练导出 | 是，训练文本直接由 `instruction/input/output` 模板化 | **已处置**：输出目录写出 `DATA_PROVENANCE.json`，见 1.7 |

也就是说：**sidecar 不随文件走，而 benchmark / RAGAS 的产物才是真正会被转发的那份
文件**。本轮把这三个产物的写出路径补上了机器可读标识（`data_class` /
`carries_real_regulatory_claims` / `notice`），风险因此从"整批产物无标识"降到
"原始夹具行无标识"。

标识**由数据集推导**（`benchmarks/provenance.py::dataset_data_provenance()`，查
`DATA_MANIFEST.json`），而不是写死。原因：`--dataset` 与 RAGAS 的 `dataset_path`
接受任意 JSONL。写死 `SYNTHETIC` 会在指向运维方自有语料或经授权真实语料时变成一句
假话——而"把真实数据标成合成"比不标更危险。清单里查不到的路径得到
`data_class: UNCLASSIFIED` 与 `carries_real_regulatory_claims: null`，且**不写声明**：
它拿不到任何断言，包括那句听起来让人放心的"这不是真实法规数据"。

同理，`EvaluationReport` 的默认值是 `UNCLASSIFIED` / `None` 而不是 `SYNTHETIC` /
`False`。否则读入一个在本变更之前写出的旧报告时，默认值会把"没有来源信息"追认成
"合成且无真实法规主张"——一句关于本进程从未检查过的数据集的肯定陈述。

### 1.4 本轮刻意未处置：给原始夹具行加标识（数据集变更）

给 JSONL 每行加 `"_data_class": "SYNTHETIC"` 是最直接的解法，但它是**数据集版本
变更**，不是元数据补充。本轮先做影响分析，是否执行留给下一步决定。已确认的约束：

**解析器/索引器/评测器审计结果——没有任何一个会因为新增顶层字段而失败。**

| 读取方 | 行为 |
|---|---|
| `benchmarks/dataset.py::load_queries` | 只取具名字段，`raw` 原样保留；无多余键拒绝 |
| `benchmarks/golden_set_contract.py` | 只对**缺失/非法必填字段** fail-closed，从不拒绝未知键 |
| `tests/evaluation/ragas_eval.py::format_for_ragas` | 直接下标取 4 个字段，未知键不进 RAGAS 输入 |
| `tests/evaluation/answer_eval.py::AnswerEvalSample.from_dict` | 具名字段进 frozen dataclass，未知键丢弃 |
| `offline/finetune_qlora.py::load_training_data` | 只取 `instruction/input/output` |
| `scripts/validation/build_annotation_workpackage.py` | 只复制具名键 |

**真正会被改动的东西（必须一起做，否则就是回归）**：

1. `golden_set.jsonl` 的 sha256 `36cdaf44…c7df` 被
   `tests/validation/test_golden_set_evidence_docs.py:72` **硬钉**，且同值记录在
   `docs/validation/rag-eval-readiness.md:31,45`（一次已测量的 0/301 契约结果）。
   改字节必须同时更新测试与该文档，否则 CI 失败。
2. `annotation_workpackage_v1.jsonl` 与生成器输出**逐字节相等**
   （`tests/test_annotation_workpackage.py:98`）。标识必须加在生成器里并重新生成，
   否则两者立即漂移。
3. `sample_id` 由**行序号**派生（`benchmarks/dataset.py:183,193`）。新增字段不改变
   行数与顺序，因此 `sample_id` 与 `sample_ids_hash` 不变——这是选择"新增顶层字段"
   而非"插入行"或"重排"的关键理由。多个测试按固定 id 取样
   （`test_review_regressions.py:1158` 的 `["0000","0002"]` 等），重排会直接破坏它们。
4. `benchmarks/corpus.py::_sample_hash` 对**排序后的 `contexts` 文本**取哈希。
   只要不改 `contexts` 内容，`sample_hash` 不变。
5. `tests/evaluation/ragas_eval.py::sample_id_for` 对 `question` 取哈希。改
   `question` 会改 `sample_id`；不改则不变。
6. 行数 301 在 `tests/integration/test_retrieval_benchmark_blocking.py:100` 与
   `tests/validation/test_golden_set_evidence_docs.py:71,77` 被断言。

**因此推荐的最小数据集变更（若决定执行）**：

- 只给 6 个 SYNTHETIC 评测资产加**一个**顶层字段，例如
  `"_data_class": "SYNTHETIC"`，值取自 `DATA_MANIFEST.json` 的 `class`；
- 同时把 `record_marker` 从 `none` 改为 `inline:_data_class`，删除
  `record_marker_absent_reason`；
- `golden_set.jsonl` 按第 1–6 条同步更新 sha、重新测量并重写
  `docs/validation/rag-eval-readiness.md` 的 0/301 段落，并在该文档写明
  "数据集版本已升，旧指标与新指标不可直接比较"；
- `annotation_workpackage_v1.jsonl` 由生成器重新产出并提交；
- 不引入任何未经权威来源核对的法规数值，不改写任何现有文本字段。

**同时要承认这条方案的上限**：行内标识只随**整条 JSON 记录**传播。用 `jq .contexts`
抽字段、或把 `contexts` 数组粘进聊天框的人，带走的仍然是未标注文本。字段级标识
无法解决这个问题；要解决只能改写文本本身，而那会改变被测信号。本轮不制造这种
不可信数据。

**2026-12-26 执行记录**：三个黄金集家族文件
（`tests/evaluation/golden_set.jsonl`、`tests/evaluation/golden_set_expanded.jsonl`、
`tests/evaluation/sample_golden_set.jsonl`）的每条记录现已带顶层
`"_data_class": "SYNTHETIC"`，取值来自 `DATA_MANIFEST.json` 的 `class`；对应清单
条目改为 `record_marker: "inline:_data_class"` 并删除
`record_marker_absent_reason`。既有字段值、行数与顺序均未改变。这是 2026-12-26 的
仅元数据修订，相关哈希更新见 `docs/validation/rag-eval-readiness.md` 的说明。
剩余三个资产（`tests/evaluation/answer_eval_set.jsonl`、
`offline/finetune_data.json`、
`tests/evaluation/golden_set_v2/annotation_workpackage_v1.jsonl`）由原 `threadfin` 分支 ticket 02
处理，并于 2026-12-27 通过 followup #01（`b15660c`）一并整合。以上原始分析保留为当日历史记录。

**2026-12-26 关闭记录（源自原 `threadfin` 分支 ticket 01/02；2026-12-27 合入 `b15660c`）**：全部六个合成评测资产的每条记录/对象
现已带顶层 `"_data_class": "SYNTHETIC"`，取值来自 `DATA_MANIFEST.json` 的 `class`：
`tests/evaluation/golden_set.jsonl`、`tests/evaluation/golden_set_expanded.jsonl`、
`tests/evaluation/sample_golden_set.jsonl`（原 `threadfin` ticket 01），以及
`tests/evaluation/answer_eval_set.jsonl`、`offline/finetune_data.json` 与
`tests/evaluation/golden_set_v2/annotation_workpackage_v1.jsonl`（原 `threadfin` ticket 02；
工作表由生成器重新产出）。六个清单条目均改为 `record_marker: "inline:_data_class"`
并删除 `record_marker_absent_reason`。标注工作表生成器通过
`benchmarks.provenance.declared_data_class` 从源数据集清单 `class` 派生
`_data_class`；未登记来源不写该字段，不默认标为 `SYNTHETIC`。既有字段值、行数与
顺序未因本项改变。
**剩余限制（未关闭，且不由本项解决）**：行内标识只随整条 JSON 记录传播。用
`jq .contexts` 抽取字段或直接粘贴 `contexts`/`question` 等字段值时，标识不会跟随；
字段级投影仍可能脱离声明单独传播，要解决只能改写被测文本本身。原始分析与建议保留
为历史记录。

### 1.5 本轮未处置的原始理由（保留）

`offline/finetune_data.json`、`tests/evaluation/golden_set*.jsonl`、
`tests/evaluation/sample_golden_set.jsonl`、`tests/integration/testdata/queries.json`
本轮**保持原样**。理由与代价：

- 这四类文件的法规措辞本身就是**被测信号**：检索评测要测的就是"问题里的法规实体
  与语料里的法规条款能否对上"。把实体名换成 `DEMO-*` 会改变检索难度分布，而当前
  评测尚未产出可发布结果；
- 修正数值需要权威来源，反而会把一份"明确标注为虚构"的夹具变成"部分可信"的混合体，
  风险更高；
- 每一条资产现在都在 `DATA_MANIFEST.json` 里显式声明 `record_marker: "none"` 与
  `record_marker_absent_reason`，由 CI 强制。这个缺口从此是**可追踪的已知状态**，
  而不是沉默——这正是它之前的问题所在。

**残余风险（必须承认，不等于已解决）**：sidecar 声明需要读者打开旁边的说明文件。
一份被单独转发、粘贴或检索命中的 `golden_set.jsonl` 行，脱离 sidecar 后仍然读起来
像真实法规结论。1.3 的产物侧标识把最常见的转发路径堵住了，但**原始夹具行的这个
缺口本轮没有关闭**，也没有把它记为已解决。

**2026-12-26 更正**：以上"原始夹具行没有行内标识 / 缺口未关闭 / 待决定是否执行
1.4 数据集版本变更"描述的是 2026-12-26 更早时点的状态。六个合成评测资产的记录级
`_data_class` 已由 ticket 01 与 ticket 02 于 2026-12-26 完成，见 1.4 的关闭记录；
字段级投影限制仍然存在。下方保留原历史分析及未勾选清单，不追改成当时已完成。

**待人工完成的核验**：

- [ ] 决定是否执行 1.4 的数据集版本变更（这是工程决定，不需要法规资质）。
- [x] ~~处置 `HUMAN_ANNOTATION_BACKLOG.md`~~ —— 已完成，见 1.6。
- [ ] 在引入真实语料前，由具备化妆品法规资质的人逐条审阅下表中的断言，给出"可公开引用
      的公开来源"或"必须删除"的结论。逐条状态见
      [`REGULATORY_REVIEW_CHECKLIST.json`](REGULATORY_REVIEW_CHECKLIST.json)（见 1.8）。
- [ ] 确认引用源名称的准确写法（例如标准全称、现行版本号、发布机构）。
- [ ] 确认哪些类别（防腐剂、防晒剂、禁限用组分）在目标司法辖区内确实存在限量表，
      避免夹具暗示不存在的机制。
- [ ] 决定 1.2 的四个来源是否接受"sidecar 声明即充分"，还是需要在 JSONL 行内增加
      自描述字段。前者更省事，后者在文件被单独传播时更稳。

### 待核验断言清单

以下断言出现在合成夹具中，均为**虚构占位值**，按主题分组：

| 主题 | 夹具中的断言形态 | 核验要点 |
|---|---|---|
| 铅 / 汞 / 砷 / 镉 / 锑 限量 | 统一给出 mg/kg 数值，并声称适用某统一标准 | 真实限量通常**按品类分别规定**，不存在"适用于所有化妆品类别"的单一数值 |
| 烟酰胺 / 透明质酸钠 / 泛醇 / 神经酰胺 / 积雪草提取物 / 甘草酸二钾 | 给出"最大允许浓度"式百分比 | 需确认这些原料在目标辖区是否**根本不在限用清单内**；若不在，夹具的提问方式本身会诱导模型编造限量 |
| 熊果苷 / α-熊果苷 / 曲酸 / 壬二酸 | 给出"最大允许浓度"式百分比 | 需确认限量是否存在及其适用部位 |
| 视黄醇 | 给出驻留 / 淋洗两档浓度 | 需确认现行限量的实际数值与适用部位 |
| 水杨酸 | 给出驻留类浓度 | 需确认现行限量；部分辖区对儿童化妆品另有限量 |
| 甲基异噻唑啉酮（MIT） | 给出 "0.01%" 类限用数值 | 需确认现行限用与禁用状态；该原料在不同辖区的状态差异较大 |
| 果酸 | 给出百分比区间 | 需确认是法规限量还是 pH 条件下的使用建议 |
| 防腐体系 | 给出复配原则与 pH 活性区间 | 属配方常识而非法规结论，夹具中不应以法规口吻表述 |
| 备案 / 注册 | 给出材料清单、办理周期与编号格式 | 需确认现行制度（备案制 / 注册制的划分、编号规则）与夹具所述一致 |
| 功效宣称 | 引用《化妆品功效宣称评价规范》给出四类证据 | 需确认现行规范中的证据类型表述 |
| 标签与 INCI | 给出含量降序、"1%" 标注阈值等 | 需确认现行标签规则的准确表述 |
| 功效倍数 | "保湿 ×1000 倍"等 | 此类表述**不应**出现在任何监管语境中，核验时建议直接从夹具中删除而非修正 |
| 包装材料 | 引用 GB 4806 系列 | 需确认食品接触材料标准是否适用于化妆品包装；类别适用性存疑 |

> `data/mock_generator.py` 此前是上表中"铅 / 汞 / 砷 限量"一行的另一处来源，
> 已按 1.1 改为 `DEMO-TRACE-*` 虚构示踪物，不再使用真实重金属符号。

### 1.6 已处置：人工标注任务单的披露边界

**问题**：`audit_annotations.py` 生成的 `HUMAN_ANNOTATION_BACKLOG.md` 会把黄金集的
`question` 原文截断为前 60 字、最多输出 60 条到 Markdown 表格，而该文件此前**不含
任何数据来源声明**。标注工作单恰恰是最可能被单独转发的那份文件——它要发给标注人、
贴进工单、发给审阅方——而转发它的人不会同时转发旁边的 sidecar。

**已执行的处置**（只加披露，不改夹具）：

- `build_backlog()` 通过 `benchmarks/provenance.py::dataset_data_provenance()` 按
  `--source-dataset` 的**实际路径**解析类别，与 benchmark / RAGAS 产物共用同一套
  查表机制，不新增第二套分类；
- 披露块写在**标题之后、问题表格之前**：数据类别、`carries_real_regulatory_claims`、
  源数据集路径与其 SHA-256、样本数，以及合成声明全文（中英双语）；
- 源数据集**不在清单中**时得到 `UNCLASSIFIED` 与 `UNCLASSIFIED_DATA_NOTICE`：
  既不断言其为合成，也不断言其为真实法规资料，只声明"来源未经登记"；
- `sample_id`、`question` 摘要、排序、待标注数量与人工审阅状态的计算逻辑**一字未改**，
  也不自动补全任何标注结果，不把待审数据标记为 `REVIEWED`。

**边界**：这让 Markdown 单独传播时读者能看到数据性质，但**不改变**原始 JSONL 行没有
行内标识这一事实——那一项仍是 1.4 描述的数据集版本变更，未在本次执行。

**2026-12-26 更正**：上述"原始 JSONL 行没有行内标识"是 1.6 执行时点的历史状态；
随后同日的 1.4 关闭记录已为全部六个合成评测资产加入记录级 `_data_class`。1.6 的
Markdown 披露范围本身未变，字段级投影限制仍适用。

回归用例见 `tests/validation/test_annotation_backlog_disclosure.py`，覆盖已登记合成
数据、未登记数据、仓库外路径、空标注集，以及"只保留文件前半部分"的独立传播场景。

### 1.7 已处置：QLoRA 训练输出的披露

**问题**：训练输入 `offline/finetune_data.json` 的合成性质写在
`offline/DATA_PROVENANCE.md`（sidecar），但**输出侧没有**。训练完成后输出目录里只有
adapter 权重和一份 `README.md` 模型卡，模型卡记录了训练数据路径、LoRA 超参与
base model，却完全没有说明该路径的内容是虚构占位值。adapter 是真正会离开本机的
东西：它被复制进 `models/`、由 vLLM 加载、挂到服务栈上，而训练夹具不会跟着走。

**已执行的处置**（新增 `offline/training_provenance.py`，**不改动训练语料**）：

- 训练完成后在输出目录写出机器可读的 `DATA_PROVENANCE.json`，并把同一份内容渲染进
  模型卡 `README.md`；
- 类别与 SHA-256 同样由 `dataset_data_provenance()` 推导，不写死 `SYNTHETIC`；
  `--data_path` 指向未登记语料时得到 `UNCLASSIFIED`，**既不默认合成，也不宣称合规**；
- 三件事分开记录，不混为一谈：
  | 字段 | 含义 |
  |---|---|
  | `training_input` | 训练语料是什么：类别、SHA-256、记录数、解析方式 |
  | `training_run` | 本次脚本做了什么：base model、量化、LoRA 与训练超参。自述，未经独立复现 |
  | `capability_evidence` | 有人**证明过**什么。恒为 `regulatory_correctness_evaluated: false`，`benchmark` 与 `reviewed_by` 恒为 `null` |
- 合成训练数据额外标注：训练产物**不得**用于真实化妆品配方合规判断、成分限用判定或
  对外法规答复（中英双语）。

**边界**：本项**没有**产出真实 adapter 权重，也**没有**重新训练任何模型——仓库中
不存在可验证的训练产物。因此验证仅限于代码级：`build_training_provenance()` 与模型卡
渲染的单元测试，以及用 mock 参数驱动 `_write_model_card()` 的端到端路径。
`capability_evidence` 的语义边界（"训练收敛 ≠ 法规正确"）目前是**声明**而非
**测量**：要把它变成测量结果，需要一次真实的、与法规正确性相关的评测，本轮未执行。

回归用例见 `tests/offline/test_training_provenance.py`。

### 1.8 已建立：法规断言专业复核工作流

**问题**：上方的"待核验断言清单"是一张按主题分组的散文表。它没有逐条状态、没有
审核人、没有审核日期、没有对应的来源与版本，因此"部分已核验"与"完全未核验"看起来
一样，也无法被二次审核者追溯。更关键的是：**没有任何机制阻止状态被改写**。字段
全都可编辑的追踪器没有"哪种编辑是正当的"这条规则，于是 `VERIFIED` 可以被任何
工具敲进去——包括一个从未读过法规的工具。

**已执行的处置**：`scripts/validation/regulatory_review.py` +
[`REGULATORY_REVIEW_CHECKLIST.json`](REGULATORY_REVIEW_CHECKLIST.json)。

每条记录包含：数据文件与记录定位、法规形态字段、断言类型、是否为明确的合成占位值、
独立传播与误读风险、待核验的权威来源与版本、审核人 / 审核日期 / 审核结论、再分发
许可、最终状态。

五种状态按**允许的动作**而非按听起来的好坏排序：

| 状态 | 含义 | 能否由 AI / 脚本写入 |
|---|---|---|
| `PENDING_REVIEW` | 尚无具备资质者判断。新条目的唯一初始状态 | 是（创建时即为待审） |
| `VERIFIED_WITH_SOURCE` | 已对照**可引用、带版本**的权威来源核实 | **否**，见下 |
| `SYNTHETIC_ONLY` | 已确认为刻意的虚构占位值。终态 | 是（对夹具而言即正确终态） |
| `REJECTED` | 已确认错误并撤出使用 | 否 |
| `BLOCKED_BY_LICENSE` | 因许可未确认而不得使用或再分发 | 否 |

`VERIFIED_WITH_SOURCE` 只能经 `promote_to_verified()` 到达，该函数拒绝所有捷径：
缺少具名审核人 / 日期 / 结论 / 来源 / **版本** 任一项即报错；许可为
`NO_REDISTRIBUTION` 时拒绝；**已声明为合成占位值的条目一律拒绝**——核实一段刻意
编造的文本等于把它改写成真实法规内容，与本任务第 6 条边界直接冲突。

当前 15 条全部处于 `SYNTHETIC_ONLY`，**无一条 `VERIFIED_WITH_SOURCE`**。
这不是进度，而是准确状态：这些断言本就是虚构夹具，正确终态就是"仅作合成"，
而不是等待核实。

> 一处与旧表的**事实更正**：`GB 4806` 包装材料断言只出现在
> `offline/finetune_data.json`（第 36 条记录的 `output`），检索类夹具中出现次数为 0。
> 旧表把它与黄金集并列，此处按实测更正。

**边界**：引入真实法规资料前必须先确认来源与再分发许可，**不默认复制受许可限制的
标准全文**。`license` 默认为 `UNKNOWN`，且按阻塞项处理——公开发布不等于允许再分发。
这部分工作见第 2 节，仍未开始。

校验命令：`python3 scripts/validation/regulatory_review.py --check`
（已接入 CI）。回归用例见 `tests/validation/test_regulatory_review_checklist.py`。

---

## 2. 法规语料引入的许可核验

**问题**：本仓库当前**不包含**任何真实法规语料。引入真实语料前必须确认许可。

**待人工完成的核验**：

- [ ] 确认目标辖区内法规文本的**再分发许可**（公开发布 ≠ 允许再分发）。
- [ ] 确认是否需要署名、版本标注或链接回原文。
- [ ] 确认标准组织（ISO、团体标准）的版权条款。
- [ ] 对许可无法确认的材料，按 `offline/source_trust.py` 的 `UNTRUSTED` 级别进入隔离区，
      不进入可激活索引。
- [ ] 记录每份材料的授权依据、许可范围与可公开字段，写入
      [`DATA_MANIFEST.json`](../../DATA_MANIFEST.json)。

---

## 3. Git 历史中的已移除内容

**问题**：本轮从工作树移除的历史生产数字与职业材料仍可从历史 commit 恢复。

**背景**：[`DATA_PROVENANCE.md`](../../DATA_PROVENANCE.md) 第 6 节说明，
本仓库**未**执行 `git filter-repo`、强推或删除分支 / 标签。

**本轮已处置（可逆的公开元数据）**：

- GitHub Issue 与 Pull Request 的**标题与正文**已完成中性化改写，范围为
  Issue #19 / #20 / #22 / #24 / #35 / #47 / #52 / #53 / #58 / #61 与
  PR #15 / #21 / #23 / #25 / #28 / #30 / #33 / #34 / #36 / #48 / #55 / #57 / #67 /
  #68 / #69，另加 Issue #24 / #47 的两条评论。技术背景、问题原因、结果与
  commit / PR / issue 引用全部保留；先前的企业生产规模数字改为引用其
  `HISTORICAL_PRODUCTION` 分类而非复述数值。
- Release `v2.4.0` 的说明与仓库 About 元数据经检查**无需修改**。

**上表不是完整清单——2026-10-18 复核发现的遗漏**：

以下公开元数据**仍原样保留**首次措辞，本轮及上一轮都未改写。改写它们会改变已发布的
共享对象，且涉及对外表述的判断，因此**不在本次增量审计中自动执行**，留待人工决定：

| 对象 | 仍公开的内容 | 为什么被遗漏 |
|---|---|---|
| PR #94 正文 | 前企业产品名与"离职后个人独立复现"的来源说明 | 上一轮按"技术文档同步"归类，未纳入中性化范围 |
| PR #96 正文 | 按 SHA 直接指向已移除的 docs/finalization/RESUME_CLAIMS.md，并自述其为最敏感对象 | 披露本身是治理行为，但其公开措辞复述了求职材料的性质 |
| PR #92 / #93 正文 | 直接点名 `INTERVIEW_GUIDE`、`RESUME_CLAIMS` 文件名 | 未纳入中性化范围 |
| Issue #47 / PR #57 正文 | 复述了工作树已删除的旧指标数值 | 仅核查了工作树，未核查 PR/Issue 正文 |

**待人工完成的核验**：

- [ ] 确认被移除的内容中是否包含必须吊销的资产（真实凭据、商业秘密）。
      **本轮扫描未发现真实凭据**；工作树移除内容为企业规模数字与职业材料描述。
      这些描述的措辞属于治理用词，**不能**据此断定已发生商业秘密泄露。
- [ ] 决定上表所列 PR / Issue 正文是否需要中性化改写。改写是可见的对外变更，
      应当逐条判断，而不是由一次自动扫描批量执行。
- [ ] 若确需历史重写，单独申请授权，并按"先吊销 → 再评估 → 最后授权执行"的顺序进行。
      已确认可从 `main` 历史按 SHA 访问的对象见本节末表。
- [ ] 确认公开标签的处理方案。本轮**未**删除、未迁移任何标签，因为那属于
      不可逆的共享对象破坏操作。**但下节记录的复核结果把标签问题从"只是命名问题"
      升级为"标签指向的树里有内容"**，需要按内容而不是按命名决定。

### 当前仍可从 Git 历史访问的对象

以下内容均已从工作树移除，但对象仍可通过 `main` 的历史 commit 访问
（例如 `git show <sha>:<path>`）。路径按普通文本书写而非代码块——这些文件在当前
树里不存在，`check_repo_consistency.py` 会把反引号包住的失效路径判为漂移。

| 已移除内容 | 引入 / 最后修改 | 性质 |
|---|---|---|
| docs/finalization/RESUME_CLAIMS.md | `f3d0305` 引入，`91f70a8` 删除 | 个人职业表述与求职主张的清单。**这是本轮识别出的最敏感对象**：内容是个人对自身经历的陈述与前雇主项目的背景说明，不是源代码。是否需要清除需要单独授权 |
| docs/finalization/INTERVIEW_GUIDE.md | `f3d0305` 引入，`91f70a8` 删除 | 面向技术评审的问题清单 |
| docs/interview-readiness-final-report.md | 历史提交引入，`ecd5af7`（#74）删除 | 项目状态冻结与对外表述记录 |
| docs/interview-architecture-baseline.md、docs/interview-evidence-map.md、docs/interview-walkthrough.md | 历史提交引入；`main` 上前两份已改名为 `docs/architecture-baseline.md` 与 `docs/evidence-map.md`，第三份（走查脚本）已整体移除 | 技术文档，仅旧文件名带面试措辞，内容无个人职业信息 |

### 公开标签指向的树里有内容——上一轮把它记成了"只有命名问题"

上一版本节写的是："标签**名称**含面试措辞；标签指向的树里只有技术文档，**没有**职业文件"。
**2026-10-18 复核推翻了后半句。** 就职业**文件**而言确实没有——RESUME_CLAIMS.md 与
INTERVIEW_GUIDE.md 都不在这些树里。但树里有两样当时没有被计入的东西：

- **前企业生产规模数值表。** 三个已发布标签
  （`archive/chore-final-interview-readiness-audit-336e325`、
  `archive/chore-governance-lineage-22-24-bf788b5`、
  `archive/chore-repository-truth-reconciliation-20261002-9b4d4da`）
  指向的 docs/interview-evidence-map.md 里带
  `The following numbers come from a former company production environment.` 的表，
  含文档数 / 图片数 / 内部用户数 / 短时 QPS / 生产 serving 硬件型号 / 模型迁移 / 公司奖项。
- **一段第一人称的求职话术。** 同一文件在这些树里带 `Interview framing:` 小节，
  含直接引用的自述句式。这既是求职表述，也是第三方生产事实。

因此标签不再是"只是命名不好听"的问题，而是**三个公开、可浏览的入口直接分发这两类内容**
（`https://github.com/<owner>/<repo>/tree/<tag>/docs` 即可打开）。处置方式应按内容决定：

- 删除这三个标签会移除公开入口，但**不会**从对象库移除提交；
- 彻底移除内容仍需 `git filter-repo` 重写 + 强推 + 全员重新克隆。

**本次增量审计未删除任何标签、未改写任何历史、未改写任何 PR/Issue 正文。**
删除共享标签是不可逆的公开对象破坏操作，按既有原则需单独授权；此处只把事实记录准确。

### 一个必须说清楚的边界

`scripts/check_public_repository_boundary.py` 与 `scripts/check_repo_consistency.py`
**都是工作树守卫**（它们基于 `git ls-files`）。上面整节记录的对象对这两个 CI 守卫
**天然不可见**——它们不读历史，也不读 GitHub 元数据。看到 CI 绿灯**不能**推出
"公开仓没有残留职业或企业内容"。守卫能保证的是：新提交不再引入新的越界内容。

---

## 4. 审计未覆盖的范围

- [ ] 未访问任何第三方系统的运行日志、数据库或内网，因此**无法**证明合成样例与某家
      真实企业的语料不存在意外重合。
- [ ] 未验证 Git 历史中**已删除文件**的内容合规性（对象仍可通过 SHA 访问）。
- [ ] 未对 `frontend/package-lock.json` 的传递依赖做许可逐一确认。
- [ ] 未核验 §1.2 四个来源中任何一条法规表述的真实数值——这需要资质，且当前
      定位就是虚构夹具。
