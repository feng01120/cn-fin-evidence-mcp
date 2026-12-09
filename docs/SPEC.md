# 设计规格

## 产品原则

1. **证据先于答案。** 没有页码与原文片段的数字不返回；没有任何字段缺失时静默补全，缺失即拒答。
2. **披露值优先于计算值。** 年报直接披露的比率优先；计算值必须附公式、输入字段与来源证据编号。
3. **口径显式。** 合并/母公司、本期/上期、单位、追溯重述状态必须出现在返回体中，冲突数据隔离而非合并。
4. **校验先于输出。** 勾稽不过的数据带 `fail` 返回，不允许“看起来对”就放行。
5. **错误是内容。** 数据缺失、口径不可比、指标未知，都以结构化 `error.code` 返回，由调用方决定降级；完整目录见 [ERROR_CODES.md](ERROR_CODES.md)。

## 证据对象

```json
{
  "evidence_id": "600519-2025-revenue",
  "stock_code": "600519",
  "period": "2025",
  "report_date": "2025-12-31",
  "announce_date": "2026-03-27",
  "evidence_level": "verified",
  "metric": "revenue",
  "value": 168838102514.79,
  "unit": "元",
  "page": 56,
  "snippet": "其中：营业收入168,838,102,514.79147,693,864,158.69",
  "bbox": {"x0": 100.3, "y0": 712.4, "x1": 520.0, "y1": 730.0},
  "zero_type": null,
  "quality": "pass"
}
```

六元组为 `[公司, 期间, 指标, 数值, 单位, 页码+原文片段]`，缺一即拒答。主键为 `(stock_code, report_date, announce_date)`，同一报告期多次修订按披露日隔离。

`evidence_level=structured` 时没有页码证据，`evidence=[]`、`quality` 至少为 warning；它只作为 verified 缺值时的 fallback，不能冒充 `verified`，也不能覆盖已验证值。重大追溯条目 `quality=fail`。

结构化条目额外带 `api_notice_date`。当该披露日晚于数据集 `announce_date` 时，与 verified 的差异标为 `restatement`；差异超过 25% 标为 `restatement_material`，并升级为 fail。新浪第二源先用于三源比对，东方财富也缺值时才作为第二 fallback。

## 工具边界

- 只读，不提供写操作。
- 按报表/维度拆分工具，不提供 `query_financials(任意问题)` 这类万能入口。
- `outputSchema` 统一为 `data` / `evidence` / `meta` / `quality`。
- `get_statement` 单页最多返回 200 行；`next_cursor` 是当前结果集的非负整数偏移，末页为空字符串；格式非法、带前导零、非字符串或越界均返回 `CURSOR_INVALID`，不抛异常。
- 行级 `get_statement` 只返回能在对应页命中科目名与数值的行；否则不写入。
- `get_evidence` / `verify_fact` 才允许使用 structured fallback（东方财富优先、新浪第二）；返回时必须标注 `evidence_level=structured`、`source_provider`，且 `quality` 为 warning 或 fail。
- `get_source_comparison` 并排返回 verified / 东方财富 / 新浪三源值与差异；三源不一致不自动改写任何一方。
- 科目拦截同时校验指标、报表归属、科目别名；错误报表直接返回 `SUBJECT_MISMATCH`。
- 公开工具 schema 由 [`tool_schema.json`](tool_schema.json) 快照锁定；工具名、描述、输入/输出 schema 的任何变化都必须显式更新快照并审阅 diff，CI 与门禁会拒绝未同步的版本。
- `README.md` 与 `README.en.md` 的工具表由 `scripts/check_docs.py` 与 [`tool_schema.json`](tool_schema.json) 逐名按序比对；缺失、多出、重复或顺序漂移即退出 1，并指出具体工具。
- GitHub Issue 表单（证据争议、安装/客户端）与 PR 模板由 `scripts/check_templates.py` 静态守卫：必填字段、标签、复现命令的 shell 渲染、敏感信息提示与疑似密钥任一缺失或漂移即退出 1，并指出文件与字段；该检查已接入 `scripts/check_docs.py`。
- 证据原文全量复核器独立读取 PDF，核对 SHA-256、页数、fact/row 计数、页码、片段、数值与 bbox；`data/evidence_source_report.json` 只记录相对路径与失败定位。
- 核心证据黄金基准集固定 12 个案例，覆盖 7 个证据工具、4 类拒答、1 条已复核重述与 1 条 structured 无页码；`scripts/run_evidence_benchmark.py` 生成 `data/benchmark_report.json`，预期错误码、页码或质量状态不符即失败。
- 门禁命令清单由 `scripts/check_gate_commands.py` 守卫：在 AUTO-DEV 环境下只读比较 `project.json` 的 `required` 与 `verify_all.py` 的 `STEPS` 名称、顺序、数量，任一漂移退出 1；独立仓库没有 `project.json` 时安全跳过，不执行任何测试或审计命令。
- 版本一致性由 `scripts/check_version_consistency.py` 守卫：核对 `pyproject.toml` 的 `[project].version`、`fin_evidence.__version__`、`CHANGELOG.md` 最新版本、`docs/RELEASE_NOTES.md` 标题与 README 发布链接；版本缺失、标题格式不统一、版本乱序或任一漂移退出 1。
- 依赖许可证覆盖由 `scripts/check_dependency_licenses.py` 守卫：读取 `pyproject.toml` 的 `[project].dependencies`，按 PEP 503 规范化包名后与 `THIRD_PARTY_LICENSES.md` 的“组件 / 许可证”表格逐项比较；缺失、多出或重复条目退出 1。该检查已接入 `scripts/check_docs.py` 与 CI 的 docs job；`[build-system].requires` 不计入运行时直接依赖。
- `doctor` 汇总 `datasets_with_pdf` / `datasets_missing_pdf` / `pdf_meta_mismatch`，并输出 `quality_gate_pass` / `quality_gate_warning` / `quality_gate_fail`、`cross_source_pass` / `cross_source_pass_with_restatement` / `cross_source_fail`、`datasets_missing_structured` 与 `datasets_missing_second_source`：PDF 三项按 `meta.source_file` 核对 `raw/` 的存在、缺失、重复引用与未声明文件；质量门按 `meta.quality_gate` 汇总，三源门按 `cross_source_gate` 汇总，覆盖层缺失按各数据集是否缺少 `structured.json` / `sina.json` 计数。`repo` / `custom` 缺 PDF、PDF 元数据不一致、缺 structured 或第二源时 `quality=warning`、退出码仍为 0；`package_demo` 无 PDF 原文按设计不因 PDF 缺失降级，但缺覆盖层仍降 warning。
- 审计、验收与逐数据集重建报告由 `scripts/check_reports.py` 联合守卫：重建报告必须覆盖当前 `list_datasets` 的每个 `code+year`，`quality_gate=pass`，`dataset` 指向同一路径，`fact_count` / `row_count` 与 `facts.json` / `rows.json` 条数一致；缺失、额外记录或计数漂移即退出 1。
- 审计日志哈希链校验由 `fin_evidence.audit` 提供单一实现，内置 CLI `fin-evidence audit verify` 支持 `--path` 与 `--allow-legacy`，输出 `status/records/chain_records/legacy_records`；仓库脚本 `scripts/verify_audit_log.py` 复用该实现，不再维护第二套校验逻辑。有效链退出 0，字段篡改、删除中间条或断链退出 1。
- 发布审计 `scripts/release_audit.py` 从同一次报告对象同时写入 `dist/release_audit.json` 与 `dist/RELEASE_AUDIT.md`，并更新 `dist/SHA256SUMS`、`dist/SHA256SUMS.github` 中这两个文件的哈希；`scripts/check_release_assets.py` 除核对 6 项资产哈希外，还比较 Markdown 与 JSON 的 release、generated_at、local_release_ready、检查项数量和逐项状态，Markdown 缺失或状态漂移时退出 1 并指出字段。

## 当前落地（v0.3.1 试点）

- 20 家非金融公司 × 2023–2025 年，60 个数据集；全部 `verified`、`quality_gate=pass`；5 个数据集 `cross_source_gate=pass_with_restatement`（10 个已复核真实追溯），其余 55 个 `pass`，fail 0。
- 2,016 条 facts、8,352 条 rows；60 份年报 PDF；254 项契约测试。
- wheel 与 sdist 内置 2 家公司 / 6 个数据集 demo 与 `material_review.json`；CI 的 `wheel-demo` / `sdist-demo` 作业分别在隔离 venv 中验证 demo、已复核重述识别与 `pip check`；wheel-demo 还会通过 stdio 启动 `fin-evidence serve`，校验 8 个工具、`serverInfo.version`、`restatement_match` 与 `data/raw` 零读取。
- 验收：随机 20 条证据 20/20 命中；4 项硬勾稽 240/240 pass；行级审计 0 error / 75 warning；`material_failure_count=0`、`reviewed_material_count=10`；`acceptance=true`。
- structured：60/60 数据集、1,200 指标；1,123 一致、46 追溯、10 重大追溯（已复核，`pass_with_restatement`）、21 无法核对；普通条目无页码证据只作 warning。
- 第二源：60/60 数据集、2,040 指标；1,960 一致、45 追溯、10 重大追溯（已复核）、25 无 verified、0 无对应；`verified_isolated=0`。
- MCP stdio 冒烟覆盖异常协议边界：未知 method 返回 JSON-RPC error；畸形 JSON 触发 error notification 后 server 仍响应 tools/list；非法 tool arguments 返回 `isError=true`；正常 8 工具仍校验四区块。
- 跨章节一致性尚未做；科目拦截覆盖 10 个高频指标，尚未覆盖全部指标。

## 质量门语义

- `cross_source_gate` 取值：`pass`、`warning`、`pass_with_restatement`、`fail`。
- `restatement_material` 且所有相关指标均在 `data/material_review.json` 中确认为真实追溯：`pass_with_restatement`。
- `restatement_material` 有任一未复核：`fail`。
- `verified_isolated`：始终 `fail`，不能被 review 豁免。
- 原始 `structured.json` / `sina.json` 中的 `quality=fail` 保留为审计信号；加载到工具层时，已复核条目返回 `warning + reviewed_restatement`。
- 原始 `as_reported` 与后发 `restated_comparative` 并列保存、不覆盖；后发季报比较数不能标成 `verified` 年报页证据。

## 校验

- `balance_identity`：资产 = 负债 + 所有者权益。
- `total_le_identity`：负债和所有者权益总计 = 资产总计。
- `cash_flow_identity`：经营 + 投资 + 筹资 + 汇率影响 = 现金净增加额。
- `cash_roll`：期初现金 + 净增加额 = 期末现金。
- `growth_anomaly`：营收或净利同比超过 ±50% 时给 warning，要求人工复核口径/重述，不直接判 fail。
- 0 值三分类：`零` / `未披露` / `不适用`。

## 非目标（v0.3.1）

- 不做投资建议、估值、预测。
- 不覆盖母公司报表、TTM、行业均值。
- 不承诺数据商用授权；示例仅用于原型。
- 不做扫描件 OCR 与正文跨章节比对（列入 v0.3）。
- 不把 structured 值当作 verified；没有页码证据时至少返回 warning；新浪第二源只作第二 fallback，不能冒充页码证据。

## v1.0 验收

- 50–100 家公司、三表全科目、100 个以上指标；银行/保险/券商特殊报表可选。
- 每条证据可通过页码+片段复核；抽样 100 条人工复核准确率 ≥ 99%。
- 跨章节一致性校验可定位“正文与报表打架”的具体页码。
- 持牌数据源适配层可切换；审计日志支持本地哈希链校验，导出与外部锚点待做。
