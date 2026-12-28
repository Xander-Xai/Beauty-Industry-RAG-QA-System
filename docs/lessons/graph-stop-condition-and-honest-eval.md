# 停止条件配套：两条失败路径与证据口径

> 结论与门槛见 `docs/decisions/ADR-002-knowledge-graph.md` §4.1/§6；本文只记该 ADR 未写入的失败路径。等级仅 `REPO_VERIFIED` / `LOCAL_REAL_VALIDATION`，非生产验证。

## 1. 评测集落盘位置
- 结构化评测集放 `tests/evaluation/graph_eval/`，不要放在被 `.gitignore` 覆盖的数据目录；放错会让 repo-consistency/lint gate 因规则漂移失败（会话记录的历史修正 `2b9cdd5`；UNKNOWN: 远程文档未复述该因果）。
- 已审批语料上的评测集全部 `PENDING_HUMAN_REVIEW` 时，对外只能称"工程机制验证"。
- UNKNOWN：会话记录的 `pytest 3820 passed / 21 skipped` 未在本分支复验，不作为已验证结论引用。

## 2. git 协议阻断时的发布变通
- 沙箱阻断 git push 时曾经 GitHub REST API 发布同名分支；脚本只在临时目录、未入库。这是环境变通，不是仓库能力，禁止复用为常规发布流程。
- 复用以当前 HEAD 代码为准：会话后还有 `559cff0` / `ce0dd1e` 两项修正。

## 3. 判定枚举以代码为准
- `rules/types.py::RuleStatus` = `PASS/FAIL/UNKNOWN/NOT_APPLICABLE/CONFLICT`；缺值或单位非法 → `UNKNOWN`，不是 `PASS`，也不要写 `ERROR`。
