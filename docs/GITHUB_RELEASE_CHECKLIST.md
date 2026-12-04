# GitHub 发布清单

当前状态：**已发布**。

- 仓库：https://github.com/feng01120/cn-fin-evidence-mcp
- Release：https://github.com/feng01120/cn-fin-evidence-mcp/releases/tag/v0.2.4
- 默认分支：`main`
- 版本标签：`v0.2.4`，指向 `44beb07`
- 可见性：Public

## 已完成的发布动作

1. 创建公开仓库并推送 `main`。
2. 推送 annotated tag `v0.2.4`。
3. GitHub Actions `ci` 在 Python 3.10 / 3.11 / 3.12 全部通过。
4. GitHub Actions `release` 构建 wheel/sdist，`twine check` 与安装冒烟通过，并自动创建 Release。
5. 手动补传完整离线包、源码包、审计报告与校验和。
6. 用 `SHA256SUMS` 与 `SHA256SUMS.github` 下载后逐项复核，全部一致。

## Release 资产

- `cn_fin_evidence-0.2.4-py3-none-any.whl`
- `cn_fin_evidence-0.2.4.tar.gz`
- `cn-fin-evidence-mcp-v0.2.4-60datasets-with-pdf.zip`
- `cn-fin-evidence-mcp-v0.2.4-source.zip`
- `RELEASE_AUDIT.md`
- `release_audit.json`
- `SHA256SUMS`
- `SHA256SUMS.github`

## 校验 Release 资产

```bash
python3 scripts/check_release_assets.py
```

脚本读取 `dist/SHA256SUMS`，按清单中的相对路径逐个核对 SHA-256；缺失、哈希不符或出现当前版本未列入清单的资产时退出 1，并打印相对文件名。默认忽略更早版本的历史构建文件；把 Release 下载到干净目录后可用 `--strict-extra` 要求目录内容与清单严格一致。检查只读，不会修改现有资产。清单包含 `RELEASE_AUDIT.md` 与 `release_audit.json` 时，还会核对两者头部字段、检查项数量和逐项状态，Markdown 缺失或与 JSON 漂移时退出 1 并指出字段。

`python3 scripts/release_audit.py` 会从同一次审计结果同时生成 `dist/release_audit.json` 与 `dist/RELEASE_AUDIT.md`，并更新 `dist/SHA256SUMS`、`dist/SHA256SUMS.github` 中这两个文件的哈希；不要再手工维护 Markdown 快照。

`release_audit.py` 还会核对 `data/evidence_source_report.json` 的 `status`、`failure_count` 与 `datasets` / `facts_checked` / `rows_checked` 计数；报告缺失、未通过或与当前数据漂移时 `local_release_ready=false`。

## 复现检查

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
PYTHONPATH=src python scripts/audit_data.py
PYTHONPATH=src python scripts/accept_20.py
python scripts/check_evidence_sources.py
PYTHONPATH=src python scripts/smoke_mcp.py
python scripts/release_audit.py
```

## 发布后

- README badge 已指向本仓库。
- 监控 Issue 中关于数据口径、安装失败、MCP 客户端兼容和 AGPL 的提问。
- 先不要批量开 `good first issue`，等外部用户跑通后再收口。

## 不要做

- 不要 force push 已发布 tag。
- 不要把 `data/raw`、`data/audit.jsonl`、PDF、虚拟环境或 `dist/` 提交进 git。
- 不要在未确认 PyMuPDF 商业许可前宣称“可闭源商用”。
- 不要把 OAuth token、设备码或个人邮箱写进仓库。
