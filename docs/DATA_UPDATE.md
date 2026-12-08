# 数据更新与复核 runbook

本手册说明在 `cn-fin-evidence-mcp` 中新增公司、新增年度或重跑既有年报的完整流程。适用于 v0.2.4 的 20 家 × 2023–2025 基线；所有命令都在仓库根目录执行。

## 先读：数据规模变化不是纯数据操作

当前仓库把 60 个数据集、20 家公司、2,016 facts、8,352 rows 作为基线。以下位置会硬编码这些数字，新增一个数据集就会触发检查失败：

| 位置 | 固定值 | 不同步的后果 |
|---|---|---|
| `scripts/audit_data.py` | 数据集数量必须为 60 | 产生“数据集数量”warning；启用 warning 基线时门禁失败 |
| `scripts/accept_20.py` | 随机验收固定 20 条、20 家公司 | 新增公司后变成 21 条，`acceptance=false` |
| `scripts/smoke_mcp.py` | `list_companies` 的 `meta.count` 必须为 60 | MCP stdio 冒烟直接失败 |
| `tests/test_check_reports.py`、`tests/test_release_audit.py` | 60 个数据集、2,016 facts、8,352 rows | 单元测试失败 |
| `tests/test_doctor_cli.py` | 60 个数据集、60 份 PDF、60 个质量门 pass | `doctor` 测试失败 |
| `tests/test_server.py`、`tests/test_tool_contracts.py` | 60 个数据集、20 家公司 | 工具契约测试失败 |
| `README.md`、`README.en.md`、`docs/SPEC.md`、`docs/AUDIT.md`、`DATA_SOURCES.md`、`docs/V0_3_OPTIONS.md` | 当前数据规模、测试计数与验收数字 | 文档与事实漂移 |
| `data/raw/manifest.json` | `datasets` 清单与 `count` | 发布包元数据与数据不一致 |

**结论：** 如果只是做实验，把数据放在临时目录或独立分支，不要改动默认 `data/`。如果要进入默认数据集，必须同时同步脚本、测试、文档和报告；不能通过删断言、跳过测试或放宽基线让门禁变绿。未同步时完整门禁失败是守卫在起作用，不是环境问题。

## 目录与文件契约

标准数据集目录为：

```text
data/<code>/<report_date>/<announce_date>/
  meta.json
  facts.json
  rows.json
  ratios.json
  checks.json
  structured.json
  sina.json
```

原始 PDF 只放在 `data/raw/<code>_<year>.pdf`，公告清单为 `data/raw/manifest.json`。`data/raw/`、`data/_staging/`、`data/_legacy/` 与 `data/audit.jsonl` 均被 `.gitignore` 忽略；仓库只提交派生 JSON，不提交 PDF 本体和本地审计日志。

`meta.json` 至少要能回答这些问题：

| 字段 | 要求 |
|---|---|
| `company.code` / `company.name` / `company.short_name` | 公司与代码必须与年报封面一致；代码为 6 位 |
| `period` | 报告年度，例如 `2025` |
| `report_date` | 报告期末，例如 `2025-12-31` |
| `announce_date` | 年报实际披露日；同一报告期多次修订时用它隔离版本 |
| `dataset_id` | 固定为 `<code>-<report_date>-<announce_date>` |
| `evidence_level` | 默认数据集必须是 `verified` |
| `source_type` | `annual_report_pdf` |
| `source_url` | 巨潮资讯或同等公开披露页的 HTTPS 地址，不得编造 |
| `source_file` | PDF 文件名，只写文件名，不写绝对路径 |
| `source_sha256` | PDF 的 SHA-256，必须与文件一致 |
| `page_count` / `fact_count` / `row_count` | 与 PDF、`facts.json`、`rows.json` 实际条数一致 |
| `coverage` / `quality_gate` | 来自构建结果；默认数据集要求 `quality_gate=pass` |

`facts.json` 与 `rows.json` 是证据主体：每个 fact 必须有唯一 `evidence_id`、页码、原文片段和 bbox；每个 row 的科目名与数值必须能在对应页命中。找不到原文的数字不要写入，更不要手工补一个“看起来对”的值。工具层、`scripts/audit_data.py` 与 `scripts/check_evidence_sources.py` 都会复核这些约束。

`structured.json` 与 `sina.json` 只是覆盖层：没有页码证据，`evidence_level=structured`，`quality` 只能是 warning 或 fail。它们可以用于交叉核对或 verified 缺值时的 fallback，不能冒充 verified，也不能覆盖已验证的原值。

## 1. 开新分支并确认干净基线

```bash
git status --short
python3 scripts/check_version_consistency.py
python3 scripts/check_docs.py
git switch -c data/update-000333-2026
```

`git status` 必须为空；版本一致性与文档检查必须通过。数据更新期间不要与代码重构、依赖升级混在一起；一个分支只做一批数据。

下面用同一组示例变量演示，先在一个 shell 会话里导出。实际更新时替换这组值，不要只改一个：

```bash
export CODE=000333
export YEAR=2025
export REPORT_DATE=2025-12-31
export ANNOUNCE_DATE=2026-03-31
export NAME="美的集团股份有限公司"
export SHORT_NAME="美的集团"
export SOURCE_URL="https://static.cninfo.com.cn/finalpage/2026-03-31/1225065145.PDF"
```

示例参数取自已存在的 000333/2025 数据集；原样执行会重跑该数据集。新增年度时改 `YEAR`、`REPORT_DATE`、`ANNOUNCE_DATE`、`SOURCE_URL`；新增公司时再改 `CODE`、`NAME`、`SHORT_NAME`。

## 2. 下载并确认年报 PDF

先选一个真实、已披露的年度报告，从巨潮公告页记录 `announce_date` 与 `source_url`。下载命令会校验响应内容以 `%PDF` 开头：

```bash
python3 scripts/fetch_report.py --code "$CODE" --year "$YEAR" --out data/raw
ls -lh "data/raw/${CODE}_${YEAR}.pdf"
sha256sum "data/raw/${CODE}_${YEAR}.pdf"
```

`fetch_report.py` 不会把 PDF 加入 Git；`data/raw/` 只作为本地复跑和 Release 资产来源。若下载失败、返回 HTML、PDF 页数异常或哈希与公告不符，停在这里，不要进入构建。

## 3. 构建 verified 数据集

### 3.1 批量新增年度或重建全部公司

适合给现有 20 家公司增加一个年度，或确认全量数据仍然一致：

```bash
export BULK_YEAR=2026
python3 scripts/build_universe.py --data data --raw data/raw --years "$BULK_YEAR"
python3 scripts/rebuild_universe.py --workers 4
```

`build_universe.py` 会下载缺失 PDF、复用已有 PDF、写入 `data/raw/manifest.json`，并把通过覆盖率门槛的数据复制到 `data/<code>/<report_date>/<announce_date>/`。它更新 `manifest.json` 的 `datasets` 条目，但当前不会重算顶层 `count`；进入 Release 前必须核对 `count` 与 `datasets` 条数一致。`rebuild_universe.py` 会按 `data/raw/` 中的 PDF 全量重建，并生成 `data/rebuild_report.json`。批量重建会覆盖同名 JSON；执行前确认工作区干净，必要时先提交当前基线。

### 3.2 单公司或单年度精确重跑

适合已有公司补一年、修一个数据集，不想动其他公司：

```bash
PYTHONPATH=src python3 -m fin_evidence.cli --data data build \
  --pdf "data/raw/${CODE}_${YEAR}.pdf" \
  --code "$CODE" \
  --name "$NAME" \
  --short-name "$SHORT_NAME" \
  --period "$YEAR" \
  --report-date "$REPORT_DATE" \
  --announce-date "$ANNOUNCE_DATE" \
  --source-url "$SOURCE_URL"

python3 scripts/rebuild_universe.py --only "$CODE" --workers 1
```

`fin-evidence build` 只写一个数据集；`rebuild_universe.py --only` 会用现有 `meta.json` 重建该公司的全部年份并更新 `data/rebuild_report.json`。单点构建不会自动更新 `data/raw/manifest.json`；如果该数据要进入 Release，必须另跑批量流程或确认 manifest 已补齐，不能把单点产物直接当成发布包。

新增公司时，批量路径要求在 `scripts/build_universe.py` 的 `UNIVERSE` 中加入 `(code, 公司全称, 简称)` 后再运行 `build_universe.py`。只靠 CLI 新增公司也可以生成数据集，但 `UNIVERSE` 不更新会导致下一次 `build_universe.py` 批量更新漏掉这家公司。

## 4. 检查目录、meta 与证据文件

构建完成后，先核对目录和文件：

```bash
find "data/${CODE}/${REPORT_DATE}/${ANNOUNCE_DATE}" -maxdepth 1 -type f -printf '%f\n' | sort
python3 -c "import json; p='data/${CODE}/${REPORT_DATE}/${ANNOUNCE_DATE}'; print(len(json.load(open(p+'/facts.json'))), len(json.load(open(p+'/rows.json'))))"
python3 -m json.tool "data/${CODE}/${REPORT_DATE}/${ANNOUNCE_DATE}/meta.json" | sed -n '1,60p'
```

逐项确认：

- `meta.source_sha256` 与第 2 步的 `sha256sum` 一致，`page_count` 与 PDF 页数一致。
- `meta.fact_count` / `meta.row_count` 与 `facts.json` / `rows.json` 条数一致。
- `meta.evidence_level=verified`，`meta.quality_gate=pass`；出现 warning 时不要直接提交，先判断是覆盖率、期末值缺失还是抽取问题。
- 每个 fact 的 `page` 在页数范围内，`snippet` 能在该页原文命中，`bbox` 顺序正确且不越界，`unit` 非空。
- 每个 row 的 `item` 与 `value` 能在对应页命中；`checks.json` 中不得有 `fail`。
- 任何一项不满足就回到构建或修正抽取逻辑，不得手改 `facts.json` 让数看起来对。

`meta.json` 中的 `announce_date` 必须按真实公告日填写。同一报告期出现修订版时，不要覆盖旧目录；通过新的 `announce_date` 建第二个数据集，并在返回层保留原值。

## 5. 补 structured 与新浪第二源

```bash
python3 scripts/fetch_structured.py --only "$CODE" --overwrite
python3 scripts/fetch_sina.py --only "$CODE" --overwrite
```

两个脚本只补覆盖层，不生成、不猜测数值。接口没有数据时会记录 `no_data` 并以非零退出；此时不要把手工构造的 JSON 塞进 `structured.json` 或 `sina.json`，应标记阻塞，等接口可用或由维护者决定该数据集是否暂不进入默认数据。

覆盖层要求：

- `structured.json` 的每个指标有 `source_url`、`unit`、`quality.status` 为 warning/fail，且包含 `no_page_evidence`；不得出现 `verified`。
- `sina.json` 的 `provider=sina`，每个比较项有来源 URL 与 `source_label`；`verified_isolated` 必须为 0。
- `restatement_material` 超过 25% 的差异不是普通 warning。必须按 [10 条重大追溯逐项审查](MATERIAL_REVIEW.md) 的方法回到后发报告核对原因与页码；确认后同步更新 `data/material_review.json` 与可复现的 `scripts/build_material_review.py` 条目，未复核的 material 仍按 fail 处理。
- 原始 `as_reported` 值不得被后发比较数覆盖；`restated_comparative` 单独保存，并带后发披露日与来源页码。

## 6. 审计、验收与报告

先跑一次不带基线的全量审计，查看新增 warning 与 error：

```bash
python3 scripts/audit_data.py
```

只有在确认新增 warning 是数据本身可接受的口径差异、并逐条核对后，才更新 warning 基线：

```bash
python3 scripts/audit_data.py --write-baseline data/audit_warning_baseline.json
python3 scripts/audit_data.py --baseline data/audit_warning_baseline.json
```

随后按顺序生成验收、证据源复核和报告一致性检查：

```bash
PYTHONPATH=src python3 scripts/accept_20.py
python3 scripts/check_evidence_sources.py
python3 scripts/check_reports.py
python3 scripts/verify_all.py
```

通过标准：

| 检查 | 通过标准 |
|---|---|
| `audit_data.py` | `error_count=0`；硬勾稽全部 pass；新增 warning 已逐条说明并进入基线 |
| `accept_20.py` | `acceptance=true`；随机 20 条全部命中；`material_failure_count=0`；structured 与第二源覆盖所有数据集 |
| `check_evidence_sources.py` | `failure_count=0`；所有 fact/row 的页码、片段、数值与 bbox 可回查 |
| `check_reports.py` | `status=pass`；重建报告覆盖当前每个 `code+year`，计数与数据文件一致 |
| `verify_all.py` | 14 个步骤全部 PASS，末行 `ALL PASS` |
| Git | `git status` 不出现 `data/raw/` 的 PDF、`data/audit.jsonl` 或密钥 |

当前基线为 60 个数据集、20 家公司、2,016 facts、8,352 rows、75 条 warning、231 项测试；数据规模变化后这些数字都要按实际结果同步，不能继续沿用。

## 7. 数据规模变化时必须同步的固定计数

如果数据集数量、公司数量或 facts/rows 总数发生变化，完整门禁会先在以下位置失败。按实际新值更新，并只改与本次数据相关的断言：

1. `scripts/audit_data.py`：数据集数量期望值。
2. `scripts/accept_20.py`：公司数量变化时，随机抽样目标和 `len(results) == 20` 条件；只加年度、不加公司时通常仍是 20。
3. `scripts/smoke_mcp.py`：`list_companies` 的 `meta.count`。
4. `tests/test_check_reports.py`、`tests/test_release_audit.py`：60 / 2,016 / 8,352 等断言。
5. `tests/test_doctor_cli.py`：60 个数据集、60 份 PDF、60 个 quality pass 的断言。
6. `tests/test_server.py`、`tests/test_tool_contracts.py`：`meta.count=60` 与 `20` 家公司的断言。
7. `README.md`、`README.en.md`、`docs/SPEC.md`、`docs/AUDIT.md`、`DATA_SOURCES.md`、`docs/V0_3_OPTIONS.md`：当前数据规模、测试计数与验收数字。
8. `data/raw/manifest.json` 的 `count` 与 `datasets` 清单；`data/rebuild_report.json` 必须由 `rebuild_universe.py` 重写。
9. `src/cn_fin_evidence.egg-info/PKG-INFO` 是构建产物，不要手改；重新构建包后由工具生成。

如果只是新增一个数据集、公司数量不变，`accept_20.py` 的 20 条抽样通常不用改；但只要公司数量变化，就必须改成按实际公司数抽样。所有测试更新的前提是数据已经通过审计，不能用“先把断言改小”来绕过失败。

## 8. 失败回退

开始前先提交或确认基线，保证失败时能回到已知状态：

- **构建失败、文件写了一半**：保留 `data/_staging/` 现场，不要删除原数据集；只移除本次新建且已确认路径的目录。不要使用 `git clean -fdx`，它可能删掉未跟踪的实验文件或本地 PDF。
- **已改 tracked JSON 但未提交**：对已跟踪文件使用 `git restore -- data/` 回到 HEAD；新目录按上面的边界处理。若不确定，保留现状并标记阻塞，不要猜。
- **已提交后发现计数或报告不一致**：使用 `git revert <commit>` 回退，不要改写历史或强推。
- **审计失败**：先看 `data/audit_report.json` 的 `errors`；页码、片段、哈希、单位、勾稽分别定位。不要通过删除失败数据集、放宽断言或改 warning 基线掩盖 error。
- **门禁失败但数据本身正确**：按失败步骤判断是固定计数、报告未重建、文档计数漂移还是环境依赖；同一原因修复一次，最多三次，仍失败就标记阻塞并保留报告。
- **PDF 无法获取、扫描件、接口无数据、重大追溯未复核**：直接标记阻塞，不用假数据、空片段或伪造页码通过验收。

回退后重新运行 `python3 scripts/check_docs.py` 与完整门禁，确认没有残留的临时目录、PDF 或审计日志进入 Git。

## 9. 人工复核边界

以下情况必须停下来由维护者判断，不能自动标记 done：

- PDF 是扫描件或没有可提取文本层；当前链路不支持 OCR，不能把图片页当作 verified。
- 银行、保险、券商等特殊报表格式，或年报封面/报表结构无法被现有抽取器识别。
- PDF 缺失、哈希不符、页数不符，或 facts/rows 的页码、片段、bbox 无法命中。
- `structured` 或新浪接口没有数据、返回非 HTTPS 来源，或覆盖层试图覆盖 verified 值。
- 出现 `restatement_material` 且未完成后发报告逐项复核；`verified_isolated` 始终 fail。
- 需要跨章节一致性、母公司报表、TTM 或持牌数据源适配；这些属于 v0.3 或后续路线，不在本 runbook 内自动实现。
- 数据规模变化导致固定计数、测试断言或文档数字需要调整，但还没有完成同步。

## 10. 提交前检查

```bash
git status --short
git diff --stat
git ls-files data/raw data/audit.jsonl
```

`git ls-files` 对 `data/raw` 与 `data/audit.jsonl` 应无输出。提交只包含本次数据 JSON、必要的代码/测试/文档和生成的报告；不要提交 PDF、`data/_staging/`、`data/_legacy/`、`data/audit.jsonl` 或任何凭证。

建议提交信息：

```text
data(000333/2025): add 2025 annual report dataset
```

提交后按维护手册运行完整门禁；本 runbook 不执行部署、不推送远端、不创建 Release，也不发送外部消息。
