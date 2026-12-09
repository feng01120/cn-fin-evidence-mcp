# GitHub 发布清单

当前状态：**v0.3.1 已发布（2026-12-09）**。

- 仓库：https://github.com/feng01120/cn-fin-evidence-mcp
- Release：https://github.com/feng01120/cn-fin-evidence-mcp/releases/tag/v0.3.1
- 默认分支：`main`
- 版本标签：`v0.3.1`
- 可见性：Public

## 发布前已完成的动作

1. 将 `origin/main` 的 v0.3.0 审计链/封印与本地 41 项 AUTO-DEV 加固合并，解决 README、CLI、store、audit 的双链兼容冲突。
2. 版本统一为 `0.3.1`，同步 `pyproject.toml`、包版本、CHANGELOG、Release Notes、README 与工具 schema 快照。
3. 本地 14 步门禁通过：254 项测试、60 数据集、2,016 facts / 8,352 rows、0 error / 75 warning、核心基准 12/12。
4. wheel 与 sdist 在隔离 venv 中通过：`pip check`、demo、已复核重述识别、8 个工具、`data/raw` 零读取。
5. 检查 Git 不跟踪 `data/raw/`、`data/audit.jsonl`、密钥或个人路径。

## 发布动作

1. 推送 `main` 到 `origin/main`。
2. 推送 annotated tag `v0.3.1`。
3. 等待 GitHub Actions `release` 构建 wheel/sdist、`twine check` 与安装冒烟，并创建 Release。
4. 下载 Release 资产，核对 `cn_fin_evidence-0.3.1-py3-none-any.whl` 与 `cn_fin_evidence-0.3.1.tar.gz` 的 SHA-256 与 `twine check`。
5. 把 `docs/RELEASE_NOTES.md` 作为 Release 说明，确认资产列表与 tag 指向合并提交。

## 发布结果

- `ci` 全矩阵通过：`prepare-data`、`test (3.10/3.11/3.12)`、`docs`、`wheel-demo`、`sdist-demo`。
- `release` 通过：wheel 199,150 bytes、sdist 216,855 bytes，均通过 `twine check` 与隔离安装冒烟。
- Release 说明使用 `docs/RELEASE_NOTES.md`，不再是自动生成的空说明。

## 复现检查

```bash
python3 scripts/verify_all.py
python3 scripts/verify_wheel_demo.py
python3 scripts/verify_sdist_demo.py
```

## Release 资产

- `cn_fin_evidence-0.3.1-py3-none-any.whl`
- `cn_fin_evidence-0.3.1.tar.gz`

v0.3.0 的审计链 Release 资产单独保留在 `v0.3.0` tag；v0.3.1 不重复上传 60 份 PDF 离线包，仓库 `data/` 已包含全部 JSON 数据集。

## 发布后

- README badge 指向本仓库。
- 监控 Issue 中关于数据口径、安装失败、MCP 客户端兼容和 AGPL 的提问。
- 把 `docs/CHAIN.md` 的双链兼容说明作为升级提示。

## 不要做

- 不要 force push 已发布 tag。
- 不要把 `data/raw`、`data/audit.jsonl`、PDF、虚拟环境或 `dist/` 提交进 git。
- 不要在未确认 PyMuPDF 商业许可前宣称“可闭源商用”。
- 不要把 OAuth token、设备码或个人邮箱写进仓库。
