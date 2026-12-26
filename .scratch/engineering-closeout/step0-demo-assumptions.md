# Step 0 — 收尾演示、假设与非目标

记录日期：2026-12-26
状态：工作记录（Step 0 输入；由 spec 与 README 收尾节引用，不替代证据记录）

## 一句话演示

在本地启动服务后，向系统提出一个带法规出处要求的问题：请求依次经过身份与部门权限校验、Query Rewrite、授权检索、Evidence Gate 与 Answer Gate，返回带证据引用的回答或明确的拒答；检索和评测链路可以用仓库脚本复现，缺少真实模型权重、生产部署或具名人工审核的部分明确保持 `PENDING`，不冒充已验证的生产能力。

## 必须成立的假设

| # | 假设 | 当前证据等级 | 核验方式 |
|---|---|---|---|
| 1 | 仅用 Python 3.10 与仓库依赖即可在本地启动 API 并运行目标测试，不依赖 GPU、外部模型权重或生产数据库 | `PENDING` | Step 7 实际执行并记录命令与结果 |
| 2 | 演示默认使用合成语料；合成数据只用于检索/门控实现验证，不构成真实法规结论或法律意见 | `REPO_VERIFIED` | `DATA_MANIFEST.json`、`DATA_PROVENANCE.md` 与边界检查 |
| 3 | 权限检查、Query Rewrite、Evidence Gate、Answer Gate 与降级路径的行为由确定性测试覆盖 | `REPO_VERIFIED` | 仓库测试集与 `docs/evidence-map.md` |
| 4 | `Real Corpus V1` 的既有 BM25 结果只按已记录的日期/环境/语料范围引用，不在本机重新宣称 | `LOCAL_REAL_VALIDATION` | `docs/validation/real-v1-approved-bm25-run.md`（冻结基线） |
| 5 | 真实嵌入/重排/视觉模型权重、生产部署与具名人工审核在本轮不可得，相关能力保持 `PENDING` | `PENDING` | `docs/deferred-runtime-validation.md` 与 `docs/finalization/ACCEPTANCE_MATRIX.md` |
| 6 | 六个合成评测资产的原始记录脱离 sidecar 后仍需自证 `_data_class`，否则转发/投影后会被误读为真实法规资料 | `DESIGN_TARGET` | 票 01/02 实现后由边界检查与单测提升为 `REPO_VERIFIED` |
| 7 | 读者只看 README、证据地图与数据声明即可区分已验证代码、本地实测与未执行项 | `DESIGN_TARGET` | 票 03 的 README 收尾节与文档测试 |

## 非目标

- 不提供法律意见、现行法规结论或监管时效性判定，不把合成限值/引用写成真实要求。
- 不新增真实用户数据、生产凭据、第三方私有语料或真实模型权重。
- 不声称生产部署、Dense/Hybrid 指标、真实 CrossEncoder 效果或人工审核已经完成。
- 不改变模块化单体架构、既有权限/证据门控边界或冻结的 Real Corpus V1 基线证据。
- 不引入 Spec Kit、额外 Agent 框架或重复服务路径；不把 `PENDING`/`NOT_RUN` 合并成“已完成”。
