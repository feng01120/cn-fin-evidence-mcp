# Changelog

本文件记录 `cn-fin-evidence` 的版本变更。版本标题统一为 `## vX.Y.Z - YYYY-MM-DD`，最新版本写在最前；版本号必须与 `pyproject.toml`、`fin_evidence.__version__`、[Release Notes](docs/RELEASE_NOTES.md) 标题和 README 发布链接一致。

## v0.3.1 - 2026-12-09

- 合并 v0.3.0 审计链/封印与 AUTO-DEV 41 项工程加固；两条分叉开发线统一发布。
- 审计记录同带 `prev_hash/record_hash` 与 `seq/prev/hash`，旧日志不重写，`audit verify` 与 `chain status` 均可校验。
- `get_chain_status` 成为第 8 个只读工具；schema 快照、README 工具表、MCP 冒烟与 wheel 冒烟同步。
- 版本、依赖许可证、证据源全量复核、报告一致性、文档、错误码全部接入 14 步门禁。
- 发布验收：254/254 测试、14/14 门禁、2,016 facts / 8,352 rows、0 error / 75 warning、核心基准 12/12。

## v0.2.4 - 2026-11-24

- 10 条重大追溯差异逐项复核完毕：10/10 确认真实追溯、0 条抽取错误。
- 已复核的 `restatement_material` 记 `pass_with_restatement`；未复核仍 `fail`；`verified_isolated` 始终 `fail`。
- 原始 `as_reported` 与后发 `restated_comparative` 并列保存，不覆盖原始披露值。
- `verify_fact` 支持 `restatement_match`：声称值命中后发重述值时返回 warning，而不是误报 fail。
- 补齐 GitHub 发布形态、CI、Docker、30 秒 demo、wheel/sdist 内置 demo 数据与完整发布审计。
- 发布验收：60 个数据集 / 20 家公司、2,016 facts / 8,352 rows、数据审计 0 error / 75 warning、`acceptance=true`、7 个 MCP 工具冒烟通过；发布时 52/52 测试通过。

## v0.2.3 - 2026-11-24

- 新浪第二源扩展到 34 个指标，并作为东方财富缺值时的第二 fallback。
- 10 个重大追溯指标升级为 fail，不再让超过 25% 的追溯静默通过。
- 原始年报 PDF 随完整数据包提供，便于逐页回查。

## v0.2.2 - 2026-11-24

- 增加 structured 追溯分级，区分一致、追溯与重大追溯。
- 引入新浪第二源三源交叉核对。
- 修复抽取锚点、列定位与单位一致性。

## v0.2.1 - 2026-11-24

- 增加东方财富 structured 覆盖层；无页码证据的指标只作 warning，不冒充 verified。
- 增加指标、报表归属与科目别名的三重科目拦截。
- 修复单位一致性检查。

## v0.2.0 - 2026-11-24

- 完成 20 家非金融 A 股公司 × 2023–2025 年、60 个数据集的首批证据链数据。
- 提供行级证据回查、批量重建与验收报告。
- 固定六元组证据契约：公司、期间、指标、数值、单位、页码与原文片段。

## v0.1.0 - 2026-11-24

- 首个 A 股财报证据链 MCP 原型，覆盖 2 家公司 2025 年年报。
- 提供基础 MCP 工具、PDF 抽取与证据回查测试。
