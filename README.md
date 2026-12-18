# cn-fin-evidence-mcp

[English](README.en.md) | 简体中文

A 股财报证据链 MCP 服务：返回给 AI 的每个数字都能追溯到年报页码和原文片段，查不到就拒答。

从 v0.3 起还增加了审计链与封印：证据被改过哪怕一个数字，`chain status` 都能指出是第几条审计记录、哪一份数据集。

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
[![CI](https://github.com/feng01120/cn-fin-evidence-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/feng01120/cn-fin-evidence-mcp/actions/workflows/ci.yml)
![Tests](https://img.shields.io/badge/tests-254%20passed-brightgreen)
![License](https://img.shields.io/badge/license-MIT-green)
![Datasets](https://img.shields.io/badge/datasets-60-blueviolet)

![demo](docs/demo.gif)

这个项目不把三张报表塞进向量库做问答，只把每个数字做成可回查年报页码的证据。规则只有一条：

> 找不到页码和原文片段，就不返回这个数字。

## 30 秒跑起来

源码仓库带 60 个数据集的 JSON（约 12MB）；wheel 与 sdist 内另带 2 家公司 / 6 个数据集的精简 demo 数据，安装后可直接离线运行。**两者都不需要先下载 PDF**：

```bash
python -m venv .venv
. .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e .
fin-evidence --data data demo
```

输出会展示：中国神华 2025 总资产的原披露值、后发重述值、差额、复核状态，以及错误声称值如何被拒答。

## 为什么值得单独做一个

通用 RAG 能回答“茅台毛利率多少”，但金融从业者真正需要的是：

- 这个数字来自哪一页、哪一行？
- 是年报直接披露的，还是工具算出来的？
- 合并口径还是母公司口径？单位是元还是万元？
- 本期为空，是零、未披露，还是不适用？
- 三表勾稽过没过？哪一项没过？
- 后发披露改了比较数，是正常追溯，还是抽取错误？

`cn-fin-evidence-mcp` 把这些变成结构化字段，而不是提示词里的“请不要编造”。

## 现在能做什么（v0.3.1 试点）

| 能力 | 状态 |
|---|---|
| 从年报 PDF 还原三表科目与数值 | 已实现（文本型 PDF） |
| 每个数值附带公司/期间/指标/数值/单位/页码/原文片段 | 已实现 |
| 单元格坐标 bbox | 已实现 |
| 披露值优先，计算值附公式与输入 | 已实现 |
| 三表勾稽校验（资产=负债+权益、现金流恒等、现金滚存） | 已实现 |
| 同比异常提示（±50% 触发人工复核，不直接判错） | 已实现 |
| 结构化错误、缺证据拒答 | 已实现 |
| 分页与 cursor 控制 | 单页最多 200 行；连续翻页无重复、无遗漏；非法 cursor 返回 `CURSOR_INVALID` |
| 行级科目可回查 | 科目名/数值无法在本页命中即不写入 |
| structured 覆盖层 | 60 数据集 / 1,200 个东方财富指标；无页码时显式 warning，不冒充 verified |
| 追溯重述隔离 | 差异 >25% 标 `restatement_material`；逐项复核为真实追溯后记 `pass_with_restatement`，未复核仍 fail |
| 第二数据源 | 新浪财经 60 数据集 / 2,040 个指标；先做三源交叉核对，东方财富缺值时作为第二 fallback |
| 科目拦截 | 指标 + 报表归属 + 科目别名三重校验 |
| 示例数据 | 20 家非金融公司 × 2023–2025 年，60 个数据集（2,016 facts / 8,352 rows） |
| 指标覆盖 | 34 个指标定义（31 个必需）、9 个比率 |
| 当前验收 | 随机 20 条证据 20/20 命中；行级审计 0 error / 75 warning；`acceptance=true` |
| 核心证据基准 | 12 个固定案例覆盖 7 个证据工具、4 类拒答、1 条已复核重述与 1 条 structured 无页码 |
| 审计链 | 每次工具调用上链（`seq/prev/hash`），断链能定位到第几条与原因 |
| 封印 | `chain seal` 锚定 head、条目数与 60 份数据集指纹；重写、回滚、改事实均可检出 |
| 单元/契约测试 | 254 / 254 通过（含 23 项审计链契约测试） |

## 证据被改过？审计链与封印（v0.3.0）

页码证据是存在本机 JSON 里的。把 `facts.json` 的 `value` 改掉、`page` 留着，工具照样会带着
“第 56 页”把假数字返回给 AI——**证据链变伪证链，而调用方看不出来**。v0.3.0 挡这一层：

```
entry_n.hash = H( entry_{n-1}.hash ‖ canonical(payload) )   # 每次工具调用都上链
seal.json:    entries / head / 每份数据集的指纹            # 链外锚点
```

| 你干了什么 | `chain status` 怎么说 |
|---|---|
| 改了一条审计记录 | `hash_mismatch`，并指出第几条 |
| 删掉链中间一条 | `seq_gap` |
| 改了一个数字 / 页码 / 片段 / bbox / 来源 PDF 摘要 | `dataset_changed`，列出数据集路径 |
| 删掉封印之后的尾部记录 | `entries_rolled_back` |
| 无密钥时从头重写整条链 | `seal_head_mismatch`（链自洽，但封印对不上） |
| 改 v0.2.x 留下的旧格式前缀 | `legacy_tampered` |

```bash
fin-evidence --data data chain seal      # 构建/导入数据后建封印
fin-evidence --data data chain status    # 体检：链 + 封印 + 数据集指纹
export FIN_EVIDENCE_CHAIN_KEY='…'        # 可选：升级为 HMAC，没有口令就无法重算链
```

MCP 侧对应只读工具 `get_chain_status()`，返回 `overall`（`pass / unsealed / empty / key_missing / fail`）、
`reasons` 与 `datasets_changed`。设计细节与边界见 [docs/CHAIN.md](docs/CHAIN.md)。

## 当前验收结果（可复跑）

一键完整验收：

```bash
python3 scripts/verify_all.py
```

依次运行门禁命令清单一致性、版本一致性、编译检查、254 项单元/契约测试、数据审计（warning 基线）、20 条证据验收、证据原文全量复核、核心证据黄金基准集、审计日志哈希链、审计/验收/重建报告一致性、工具 schema 快照、MCP stdio 冒烟、文档检查（含依赖许可证清单）与错误码目录一致性检查；任一步失败立即非零退出。命令与 AUTO-DEV 夜间门禁一致。

门禁清单一致性检查（AUTO-DEV 运行时比较 `project.json` 的 `required` 与 `verify_all.py` 的 `STEPS` 名称、顺序和数量；独立仓库没有 `project.json` 时安全跳过，不执行任何测试或审计命令）：

```bash
python3 scripts/check_gate_commands.py
```

版本一致性检查（核对 `pyproject.toml`、包版本、`CHANGELOG.md`、Release Notes 标题与 README 发布链接；任一漂移或 CHANGELOG 标题格式不统一即退出 1）：

```bash
python3 scripts/check_version_consistency.py
```

依赖与许可证一致性检查（核对 `pyproject.toml` 的运行时直接依赖与 `THIRD_PARTY_LICENSES.md` 的表格，缺失、多出或重复退出 1；已接入文档门禁与 CI）：

```bash
python3 scripts/check_dependency_licenses.py
```

证据原文全量复核（独立核对 PDF 的 SHA-256/页数、2,016 条 fact 与 8,352 条报表行的页码、片段、数值和 bbox）：

```bash
python3 scripts/check_evidence_sources.py
```

报告写入 [`data/evidence_source_report.json`](data/evidence_source_report.json)，只记录相对数据集路径、失败检查和定位，不写绝对路径；检查器只读，不修改 PDF 或数据集 JSON。

核心证据黄金基准集（固定 12 个案例，覆盖 7 个证据工具、4 类拒答、1 条已复核重述与 1 条 structured 无页码）：

```bash
python3 scripts/run_evidence_benchmark.py
```

案例保存在 [`benchmark/evidence_cases.json`](benchmark/evidence_cases.json)，报告写入 [`data/benchmark_report.json`](data/benchmark_report.json)。预期错误码、页码或质量状态不符时退出 1，并指出具体 case id 与字段路径。

报告一致性检查（审计报告与验收报告的公司、数据集、error/warning 与四条硬勾稽计数，以及逐数据集重建报告的 60 条记录、质量门禁、dataset 路径与 facts/rows 条数）：

```bash
python3 scripts/check_reports.py
```

文档安装示例与工具表一致性检查（JSON 示例、相对链接、脚本路径、命令占位符，以及两份 README 工具表与 `docs/tool_schema.json` 的名称和顺序）：

```bash
python3 scripts/check_docs.py
```

MCP 客户端配置示例检查（Claude Desktop / VS Code / Cursor 三份示例的 `mcpServers` / `servers` 结构、`fin-evidence` 命令、`--data` 参数与密钥扫描）：

```bash
python3 scripts/check_client_examples.py
```

公开工具 schema 快照检查（8 个工具的名字、描述、输入/输出 schema）：

```bash
python3 scripts/check_tool_schema.py
```

快照保存在 [`docs/tool_schema.json`](docs/tool_schema.json)。任何工具名、描述、输入 schema 或输出 schema 的变更都必须显式运行 `python3 scripts/check_tool_schema.py --update`，并在提交前逐行审阅 diff；默认检查与 CI 会拒绝未同步的快照，禁止静默改写公开契约。

错误码目录与源码一致性检查（源码 `_err` 调用与文档表格比对）：

```bash
python3 scripts/check_error_codes.py
```

审计日志哈希链校验（新记录必须逐条匹配 `prev_hash` 与 `record_hash`；T21 前无哈希的旧日志需要显式允许为未校验前缀）。仓库脚本与安装包内置 CLI 共用 `fin_evidence.audit` 的同一实现，安装后无需仓库 `scripts/`：

```bash
python3 scripts/verify_audit_log.py --allow-legacy
fin-evidence --data data audit verify --path data/audit.jsonl --allow-legacy
```

CI 会以 `python3 scripts/check_docs.py --execute` 在临时仓库副本和独立 venv 中重新执行 README 的安装命令；Docker 命令单独见 [`docs/DOCKER.md`](docs/DOCKER.md)，需要支持容器命名空间的宿主机。

文档检查同时校验 `.github/ISSUE_TEMPLATE` 的证据争议、安装/客户端模板与 `PULL_REQUEST_TEMPLATE.md`：模板缺失、必填字段或标签漂移、复现命令字段变化、敏感信息提示缺失都会退出 1，并指出文件与字段。

wheel 内置 demo 完整性守卫：构建 wheel，在无仓库 `data/` 的临时 venv 中安装，检查 `material_review.json`、`pip check`、`fin-evidence demo`、已复核重述识别，并通过 stdio 启动 `fin-evidence serve` 校验 8 个工具、包版本与 `data/raw` 零读取：

```bash
python3 scripts/verify_wheel_demo.py
```

sdist 安装完整性守卫：从临时源码副本构建 sdist，检查成员清单（`pyproject.toml`、`LICENSE`、`README.md`、`material_review.json` 与 6 个 demo 数据集 / 43 个 JSON），再在无仓库 `data/` 的隔离 venv 中从 sdist 安装，验证 `pip check`、`fin-evidence demo` 与已复核重述识别：

```bash
python3 scripts/verify_sdist_demo.py
```

也可以单独运行：

```bash
PYTHONPATH=src python scripts/audit_data.py --baseline data/audit_warning_baseline.json
PYTHONPATH=src python scripts/accept_20.py
```

`data/audit_warning_baseline.json` 只保存 75 条已知 warning 的分类与 SHA-256 指纹，不保存路径、PDF 文件名或原文；新增 warning 时审计退出 1，warning 减少时只列出 resolved。需要更新基线时运行 `python scripts/audit_data.py --write-baseline data/audit_warning_baseline.json`，并逐条核对 diff。

当前结果（2026-11-24）：

| 检查 | 结果 |
|---|---|
| 数据集 / 公司 | 60 / 20（2023–2025） |
| `quality_gate`（PDF 原文链路） | pass 60，warning 0，fail 0 |
| `cross_source_gate`（三源比对） | `pass_with_restatement` 5 个数据集（10 个已复核重大追溯指标），其余 55 个 pass；fail 0 |
| 随机 20 条证据回查 | 20 / 20 命中 |
| 四条硬勾稽 | 240 / 240 pass |
| 行级科目/数值页内命中 | 0 error；54 条 `cash_bs_vs_cf` 口径 warning |
| 行级审计 | 8,352 rows，0 条无法回查 |
| structured 覆盖 | 60 / 60 数据集，1,200 指标；1,123 pass / 46 restatement / 10 restatement_material（已复核） / 21 missing |
| 第二源覆盖 | 60 / 60 数据集，2,040 指标；1,960 pass / 45 restatement / 10 restatement_material（已复核） / 25 unverified / 0 missing；`verified_isolated=0` |
| 审计 | 0 error / 75 warning：10 个已复核 material 计入 `reviewed_material_metrics`，不再记 error；75 warning = 54 条现金口径 + 21 条结构化无法交叉核对 |

验收报告：`data/acceptance_report.json`；审计明细：`data/audit_report.json`；逐数据集覆盖：`data/rebuild_report.json`。

10 个 `restatement_material` 的逐项审查结论见 [`docs/MATERIAL_REVIEW.md`](docs/MATERIAL_REVIEW.md)：10/10 确认真实追溯、0 条抽取错误。门禁已按审查结论改为 `pass_with_restatement`；原始 `quality=fail` 保留在结构化源文件中作为审计信号，原始 `as_reported` 与后发 `restated_comparative` 并列保存、不覆盖。

## 故障排查

先跑环境自检：

```bash
fin-evidence --data data doctor
```

退出码 0 表示数据目录、数据集、PDF 与关键依赖都可见；输出包含 Python 版本、包版本、数据集数、PDF 数，`mcp` / `pymupdf` / `pydantic` / `requests` 版本，以及 `datasets_with_pdf` / `datasets_missing_pdf` / `pdf_meta_mismatch` 三项 PDF 覆盖计数。另输出 `quality_gate_pass` / `quality_gate_warning` / `quality_gate_fail`、`cross_source_pass` / `cross_source_pass_with_restatement` / `cross_source_fail`、`datasets_missing_structured`、`datasets_missing_second_source`：前两组按数据集 `meta.quality_gate` 与 `cross_source_gate` 汇总，后两项分别统计缺少 `structured.json` 与 `sina.json` 的数据集数。`datasets_with_pdf` 表示 `meta.source_file` 能在 `raw/` 找到的数据集数；`datasets_missing_pdf` 表示缺失或未声明 PDF 的数据集数；`pdf_meta_mismatch` 表示同一 PDF 被多个数据集引用，或 `raw/` 中存在元数据未声明的 PDF。`repo` / `custom` 出现缺 PDF、PDF 元数据不一致、缺 `structured.json` 或 `sina.json` 时 `quality=warning`，但退出码仍为 0；`package_demo` 按设计不含 PDF 原文，PDF 缺失计数照常展示但质量不因 PDF 降级，缺覆盖层仍会降为 warning。`data.data_source` 区分 `repo`（仓库 `data/`）、`package_demo`（包内 2 家公司 / 6 个数据集 demo）与 `custom`（`--data` 或 `FIN_EVIDENCE_DATA` 指定的其他目录）。数据目录不存在时退出码 2，并返回 `error.code=DATA_DIR_NOT_FOUND`。任一数据集的 `meta.json` 损坏或根节点不是对象时退出码 1，返回 `error.code=DATASET_INVALID` 与 `error.file=meta.json`，不会抛出未捕获异常。如果命令不在 PATH，先确认执行 `pip install -e .` 的虚拟环境已激活。

数据目录解析：`--data` 与 `FIN_EVIDENCE_DATA` 为空时回退到仓库 `data/` 或包内 `demo_data`；相对路径按仓库根解析，绝对路径保持不变；显式传入不存在的目录时返回 `DATA_DIR_NOT_FOUND`，不会加载任何数据集。

## MCP 客户端配置

先 `pip install -e .`。Claude Desktop / Cursor / 兼容 `mcpServers` 的客户端：

```json
{
  "mcpServers": {
    "cn-fin-evidence": {
      "command": "fin-evidence",
      "args": ["--data", "/absolute/path/to/cn-fin-evidence-mcp/data", "serve"]
    }
  }
}
```

VS Code（`.vscode/mcp.json`）：

```json
{
  "servers": {
    "cn-fin-evidence": {
      "type": "stdio",
      "command": "fin-evidence",
      "args": ["--data", "${workspaceFolder}/data", "serve"]
    }
  }
}
```

Cursor 使用 `examples/cursor-mcp.json`（`mcpServers` 容器，通常复制到 `~/.cursor/mcp.json`），数据路径同样替换为本机仓库 `data/` 目录的绝对路径。

`examples/claude-desktop.json` 与 `examples/cursor-mcp.json` 中的 `/absolute/path/to/cn-fin-evidence-mcp/data` 是文档占位符，复制到客户端配置时替换为本机仓库 `data/` 目录的绝对路径；`.vscode/mcp.json` 的 `${workspaceFolder}/data` 由 VS Code 按当前工作区展开。不要在这三份配置中写入真实密钥或个人路径。可运行 `python3 scripts/check_client_examples.py` 校验 JSON 结构、`--data` 参数与密钥残留。

MCP `initialize` 返回 `serverInfo.name=cn-fin-evidence` 和 `serverInfo.version=0.3.1`，版本与包版本、`pyproject.toml` 同源；客户端不应把 MCP SDK 版本（如 `1.30.0`）当作本服务版本。

Docker 镜像定义在 [`Dockerfile`](Dockerfile)，构建与运行命令见 [`docs/DOCKER.md`](docs/DOCKER.md)。

## 工具

| 工具 | 作用 | 关键约束 |
|---|---|---|
| `get_chain_status` | 审计链与封印体检 | 链是否连续、封印是否对得上、哪些数据集在封印后被改动；只读 |
| `get_evidence` | 按证据编号取六元组 | verified 带页码；structured 明确无页码且 evidence 为空 |
| `get_quality_report` | 勾稽与质量报告 | pass / warning / fail 计数，附 structured 与第二源状态 |
| `get_ratio` | 读取比率 | 每个比率带公式、输入值、`value_type=computed` 和证据对象 |
| `get_source_comparison` | verified / 东方财富 / 新浪三源并排 | 返回三源数值、差异与状态；结构化源不替代页码证据 |
| `get_statement` | 按报表读取科目行 | `statement` 限定三张合并报表；cursor 分页；单页最多 200 行；非法或越界 cursor 返回 `CURSOR_INVALID` |
| `list_companies` | 列出已收录公司与报告期 | 只返回元信息 |
| `verify_fact` | 核对一个声称值 | 相对误差默认 1%；重述值匹配返回 `restatement_match + warning` |

该表的工具名与顺序与 [`docs/tool_schema.json`](docs/tool_schema.json) 同步，由 `python3 scripts/check_docs.py` 校验。

返回统一为 `data`、`evidence`、`meta`、`quality` 四个区块；错误返回 `error.code`，不抛异常。全部 20 个结构化错误码、触发条件与返回形状见 [`docs/ERROR_CODES.md`](docs/ERROR_CODES.md)。

示例（`verify_fact` 命中）：

```json
{
  "data": {
    "verdict": "match",
    "metric": "cash",
    "claimed_value": 51690610946.5,
    "actual_value": 51690610946.5,
    "difference": 0.0,
    "unit": "元"
  },
  "evidence": [{
    "evidence_id": "600519-2025-cash",
    "page": 56,
    "snippet": "货币资金 1 51,690,610,946.50 59,295,822,956.89"
  }],
  "quality": {"status": "pass"}
}
```

## 一个真实案例：当数字与直觉冲突

示例数据里，五粮液 2025 年报披露营业收入 405.29 亿元，上年 891.75 亿元，同比 **-54.55%**；净利润 93.17 亿元，上年 331.93 亿元，同比 **-71.93%**。

这不是解析错误。原文第 56 页就是这么写的。工具不会替用户“修正”成看起来合理的数字，而是：

1. 返回页码、原文片段与单元格坐标；
2. 在 `get_quality_report` 里给出 `growth_anomaly: warning`，提示核对报告口径、追溯重述或业务变化；
3. 勾稽仍然 pass——因为三表内部是自洽的。

这正是证据链 MCP 与“会编数字的聊天机器人”的区别：**数据反常时，先给证据，再给警告，不悄悄替用户下结论。**

## 设计：六层落地情况

| 层 | v0.3.1 做法 | 还没做 |
|---|---|---|
| 数据层 | verified PDF + 东方财富 structured 覆盖层 + 新浪交叉核对；`(code, report_date, announce_date)` 主键；披露值/计算值分开 | 母公司报表、TTM、更多独立源 |
| 溯源层 | 六元组 + 原文片段 + bbox；行级科目也做页内命中；缺证据拒答 | 跨章节正文一致性校验 |
| 工具层 | 八个只读工具，按报表/维度拆分，双 Schema 结构化 | 批量导出 |
| 校验层 | 4 项勾稽 + 0 值三分类 + 同比异常 + 科目三重拦截 + 披露日追溯分级 | 行业口径校验、跨章节比对 |
| 合规层 | 本地审计日志 + 双链兼容（`prev_hash/record_hash` 与 `seq/prev/hash`）；`chain seal` 封印 60 份数据集指纹；可选 HMAC 密钥；数据源与授权状态在文档标注 | 权限模型、持牌源适配、外部时间戳 |
| 工程层 | 分页、截断、可组合、254 项契约测试（含 23 项审计链）；20 家 × 3 年批量重建；核心证据基准集；CI / Docker / demo | 托管演示 |

## 数据与合规

- verified 示例数据来自 20 家上市公司 2023–2025 年公开年度报告，仅用于原型与研究；源 PDF 不入 git，Release 资产单独带 `data/raw`（约 262MB，60 份 PDF + manifest）。
- structured 覆盖层来自东方财富公开三表接口，仅用于原型；没有页码证据，质量固定为 warning，不得冒充 verified，也不得用于商业再分发。
- 第二源来自新浪财经公开三表文本；先用于交叉核对，东方财富也缺值时才作为第二 fallback。两个结构化源都不覆盖 verified，也不提供页码。
- `restatement` 表示 API 披露日晚于数据集公告日，可能是后发年报追溯/重分类；`restatement_material` 表示差异超过 25%，仍需人工核对合并范围与会计政策变更。
- `scripts/fetch_report.py` 走巨潮资讯官方公告接口；**不得**把该接口用于商业再分发。
- `data/audit.jsonl` 是本地审计日志，固定字段 `time` / `tool` / `args` / `status` / `prev_hash` / `record_hash`；`args` 只保留股票代码、期间、指标等参数摘要，`items` 只记条件个数，路径统一脱敏为 `<path>`，不写完整返回体、页码原文或 `dataset_path`。每条新记录用 SHA-256 串到上一条，首条前驱为 64 个 0；该文件已被 git 与 Docker 忽略，发布 Release 或公开仓库前必须删除，边界见 [`SECURITY.md`](SECURITY.md)。
- 生产环境应替换为持牌数据源（Wind、Choice、通联等）的适配层。
- 本项目不构成投资建议；所有数值以原始年报为准。
- 代码 MIT，但 PDF 解析依赖 PyMuPDF 为 AGPL-3.0/商业双许可；闭源商业分发前必须处理，见 [`THIRD_PARTY_LICENSES.md`](THIRD_PARTY_LICENSES.md)。

## 测试

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

覆盖：六元组完整性、证据编号唯一、比率数值与证据对象、4 项勾稽、分页、命中/不匹配、未知证据/指标/游标/限流/容差拒答、缺少期初值的降级、复核重述门禁；plus 审计链 23 项（确定性序列化、断点定位、删条/换序/坏行、旧格式前缀、HMAC、整链重写、回滚、数据集指纹）。

自检报告与已知边界见 [`docs/AUDIT.md`](docs/AUDIT.md)。数据审计（需要原始 PDF）：

```bash
python scripts/audit_data.py
```

逐条检查：证据片段能否在对应 PDF 页原文中命中、页码是否越界、bbox 是否有效、源文件 SHA-256 是否一致、比率输入证据是否存在。任何一项失败返回非零退出码。

## 目录

```
src/fin_evidence/
  models.py      # 证据、比率、校验结果的数据契约
  mapping.py     # 科目别名与报表分段
  extract.py     # PDF 行还原、跨行科目合并、页码/bbox/片段
  structured.py  # 东方财富结构化覆盖层与追溯分级
  sina.py        # 新浪第二源与三源比对
  subject.py     # 指标/报表/科目三重拦截
  ratios.py      # 比率公式与勾稽
  store.py       # 数据集与审计日志
  hashchain.py   # 审计链、封印与数据集指纹（v0.3.0 起）
  server.py      # MCP 工具
  cli.py         # build / inspect / demo / chain / serve
  demo.py        # 30 秒演示
data/            # 已构建的示例数据集（JSON，随仓库）
data/_chain/     # 封印文件 seal.json（chain seal 生成）
data/raw/        # 60 份 PDF（约 262MB，不进 git，见 Release）
scripts/         # 年报下载、数据审计、demo 渲染
tests/           # 契约测试
docs/            # 审计、规格、逐项重述审查
```

## 路线图

- **v0.2（已完成）**：20 家公司 × 3 年、60 个数据集、行级证据回查、批量重建、验收报告。
- **v0.2.2（已完成）**：structured 追溯分级、新浪第二源三源比对、抽取锚点/列/单位修复。
- **v0.2.3（已完成）**：新浪扩展到 34 指标并成为第二 fallback；10 个重大追溯指标升级为 fail；raw PDF 随包。
- **v0.2.4（已完成）**：10 条重大追溯逐项复核；已复核 material 改记 `pass_with_restatement`，未复核仍 fail；原始两套口径并列保存；GitHub 发布形态、CI、Docker、30 秒 demo。
- **v0.3.0（已完成）**：审计日志哈希链与封印——每次工具调用上链（`seq/prev/hash`），断链能定位到第几条与原因；`chain seal` 锚定 head 与 60 份数据集指纹，重写、回滚、改事实均可检出；可选 HMAC 密钥。23 项契约测试。
- **v0.3.1（已完成）**：合入 AUTO-DEV 41 项工程加固；旧版扁平审计链与新链同行兼容，254 项测试、14 步门禁；依赖许可证、版本一致性、证据源全量复核与文档检查全部接入。
- **v0.3（进行中）**：跨章节一致性、扫描件 OCR、第二源进入覆盖层前的准入规则、审计日志外部签名/锚点；范围、风险与推荐顺序见 [v0.3 选项评估](docs/V0_3_OPTIONS.md)。
- **v1.0**：持牌数据源适配、多期对比、行业模板、可复现的评估报告。

## 维护

日常、每周、每月与发布前检查见 [维护周期手册](docs/MAINTENANCE.md)；完整门禁入口为 `python3 scripts/verify_all.py`。新增公司、年度或重跑既有年报见 [数据更新与复核 runbook](docs/DATA_UPDATE.md)。

## 发布

- [变更日志](CHANGELOG.md)
- [v0.3.1 Release Notes](docs/RELEASE_NOTES.md)
- [v0.3.0 Release Notes](docs/releases/v0.3.0.md)
- [v0.2.4 Release Notes](docs/releases/v0.2.4.md)
- [GitHub 发布清单](docs/GITHUB_RELEASE_CHECKLIST.md)
- [Launch Kit](docs/LAUNCH_KIT.md)

## License

MIT。数据来源与再分发限制见 [`DATA_SOURCES.md`](DATA_SOURCES.md)；依赖许可证见 [`THIRD_PARTY_LICENSES.md`](THIRD_PARTY_LICENSES.md)。
