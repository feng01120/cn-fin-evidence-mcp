# v0.3.1 Release Notes

发布日期：2026-12-09

GitHub：https://github.com/feng01120/cn-fin-evidence-mcp
Release：https://github.com/feng01120/cn-fin-evidence-mcp/releases/tag/v0.3.1

## 一句话

把 v0.3.0 的审计链与封印，和 AUTO-DEV 的 41 项工程加固合并成一个可发布版本：254 项测试、14 步门禁、8 个只读工具；旧审计日志不重写，新记录同时兼容 `prev_hash/record_hash` 与 `seq/prev/hash` 两套校验。

## 为什么发布

v0.3.0 已经能回答“证据有没有被改过”，但两条开发线此前是分叉的：一条补审计链与封印，另一条补版本、依赖、文档、证据源与错误码门禁。只发布其中一条，都会丢掉另一条已经验证过的能力。本版本先把它们合并，再用完整门禁确认没有回退。

## 合并内容

- **审计链与封印**
  - 保留 `hashchain.py` 的 `seq/prev/hash` 链、`data/_chain/seal.json`、数据集指纹与可选 HMAC。
  - `store.append_audit()` 写出的每条记录同时带 `prev_hash/record_hash` 和 `seq/prev/hash`：旧版 `audit verify` 仍能校验，新版 `chain status` 也能继续追加与封印。
  - 旧日志作为 legacy 前缀保留，不重写历史；`chain status` 会单独锚定旧前缀摘要。
- **工具与文档**
  - `get_chain_status` 成为第 8 个只读工具；工具 schema 快照、README 工具表、MCP stdio 冒烟与 wheel 冒烟统一为 8 个工具。
  - 版本号统一为 `0.3.1`：`pyproject.toml`、包版本、CHANGELOG、Release Notes 与 README 发布链接由 `scripts/check_version_consistency.py` 校验。
  - README / README.en 恢复完整发布结构，并保留 14 步门禁、故障排查、维护与数据更新入口。
- **门禁与工程加固**
  - 14 步 `scripts/verify_all.py`：门禁清单、版本一致性、编译、254 项测试、数据审计 warning 基线、20 条证据验收、证据原文全量复核、核心证据基准、审计链、报告一致性、工具 schema、MCP stdio 冒烟、文档与依赖许可证、错误码目录。
  - `scripts/check_dependency_licenses.py` 校验运行时直接依赖与 `THIRD_PARTY_LICENSES.md` 一致。
  - 证据源复核覆盖 2,016 facts / 8,352 rows，失败数为 0；核心基准 12/12 通过，覆盖 7 个证据工具与 4 类拒答。
- **数据与合规**
  - 60 个数据集、20 家非金融 A 股公司、2,016 facts、8,352 rows；240/240 硬勾稽通过；数据审计 0 error / 75 known warning。
  - 结构化源仍只作覆盖层，不冒充 verified；没有页码证据的指标保持 warning。
  - 发布包不包含 `data/raw/` PDF、`data/audit.jsonl` 或任何密钥。

## 验收

| 项目 | 结果 |
|---|---|
| 测试 | 254 / 254 通过 |
| 门禁 | 14 / 14 步通过 |
| 数据审计 | 0 error / 75 warning（warning baseline 75 known / 0 resolved） |
| 20 条随机证据 | 20 / 20 命中，`acceptance=true` |
| 证据源全量复核 | 2,016 facts / 8,352 rows，0 failures |
| 核心证据基准 | 12 / 12 通过 |
| 审计链 | `audit_chain status=pass`；旧格式前缀不重写 |
| 文档与许可证 | 23 个 Markdown 文件、40 个代码块、47 条命令、依赖许可证覆盖全部 PASS |
| 错误码 | 20 / 20 一致 |

## 边界

- 不防“建封印前已经改过”的数据；封印只锚定建立封印时的状态。
- 不防有写权限者在封印后改数据并重建封印；需要把 `seal.json` 同步到外部，或启用 HMAC。
- `chain status` 不替代外部时间戳、透明日志或第三方托管；这些仍是后续路线。
- 结构化源没有页码，不能作为 verified 证据；只能用于覆盖层与交叉核对。

## 升级

```bash
pip install -e .
fin-evidence --data data chain status
fin-evidence --data data audit verify --path data/audit.jsonl --allow-legacy
python3 scripts/verify_all.py
```

旧审计日志不需要迁移；新记录会同时写入两套链字段。首次升级后建议执行一次 `chain seal`，把当前 head、旧前缀摘要与 60 份数据集指纹写入 `data/_chain/seal.json`。
