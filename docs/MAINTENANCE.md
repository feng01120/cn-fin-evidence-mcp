# 维护周期手册

本手册适用于 v0.2.4 及之后的仓库维护。所有命令都在仓库根目录执行，只调用仓库内现有脚本，不依赖全局安装的 `fin-evidence`，也不修改证据契约、公开工具名或返回区块。新增公司、年度或重跑既有年报不在日常检查内，按 [数据更新与复核 runbook](DATA_UPDATE.md) 执行。

维护的目标不是增加功能，而是守住三条硬规则：每个数字能回到年报页码与原文片段；回不去就拒答；结构化源只能作为覆盖层，不能冒充 verified。日常检查以只读为主；会写报告或发布资产的步骤已在表中注明。

## 每日检查

每日检查用于合并前发现契约漂移，全部为只读检查，通常在一分钟内完成。

| 检查项 | 可执行命令 | 通过标准 |
|---|---|---|
| 门禁清单一致性 | `python3 scripts/check_gate_commands.py` | 退出码 0；`required` 与 `verify_all.py` 的 `STEPS` 名称、顺序、数量一致，无缺失、多出或顺序漂移 |
| 版本一致性 | `python3 scripts/check_version_consistency.py` | 退出码 0；`pyproject.toml`、包版本、`CHANGELOG.md` 最新版本、`docs/RELEASE_NOTES.md` 标题与 README 发布链接五处版本一致，CHANGELOG 标题格式统一 |
| 依赖许可证一致性 | `python3 scripts/check_dependency_licenses.py` | 退出码 0；`pyproject.toml` 的运行时直接依赖与 `THIRD_PARTY_LICENSES.md` 表格一一覆盖，无缺失、多出或重复 |
| 文档与示例一致性 | `python3 scripts/check_docs.py` | 退出码 0，末行输出 `ALL PASS`；所有 Markdown 相对链接可达，README 的 JSON、工具表、命令、Issue/PR 模板与依赖许可证覆盖均通过 |
| 工具 schema 快照 | `python3 scripts/check_tool_schema.py` | 退出码 0，输出 JSON 的 `status=pass`、`tools=7` 且 `errors=[]`；若公开 schema 确实变更，先人工审阅 diff，再单独执行 `--update`，不得在每日检查中自动更新快照 |
| 错误码目录 | `python3 scripts/check_error_codes.py` | 退出码 0，输出 `PASS 错误码目录`；源码与文档的错误码集合一致，无缺失、重复或多余 |

## 每周检查

每周至少一次，在干净工作区运行完整门禁。该入口与 AUTO-DEV 夜间门禁使用同一组 14 个步骤，已覆盖门禁清单、版本一致性、编译、单元测试、数据审计、20 条证据验收、证据原文全量复核、核心证据基准、审计日志哈希链、报告一致性、工具 schema、MCP stdio 冒烟、文档检查与错误码目录。

| 检查项 | 可执行命令 | 通过标准 |
|---|---|---|
| 完整门禁 | `python3 scripts/verify_all.py` | 退出码 0；14 个步骤均输出 `PASS`，末行输出 `ALL PASS`；任一步 `FAIL` 会立即停止，按失败步骤的输出定位，不得跳过 |

完整门禁通过是提交维护改动的必要条件。若只改了文档，也必须让文档检查与完整门禁一起通过，不能只看单步结果。

## 每月检查

每月检查打包面与安装面：构建 wheel/sdist，并在隔离 venv 中验证包内 demo 不依赖仓库 `data/`。这些检查耗时较长，但能发现“源码可跑、安装后不可跑”的回归。

| 检查项 | 可执行命令 | 通过标准 |
|---|---|---|
| wheel 安装与 demo | `python3 scripts/verify_wheel_demo.py` | 退出码 0；6 个步骤全部 `PASS`，末行 `ALL PASS`；隔离环境中的 `fin-evidence demo`、已复核重述识别和 7 个 MCP 工具均通过，`data/raw` 零读取 |
| sdist 安装与 demo | `python3 scripts/verify_sdist_demo.py` | 退出码 0；5 个步骤全部 `PASS`，末行 `ALL PASS`；sdist 成员清单包含 `pyproject.toml`、`LICENSE`、`README.md`、`material_review.json` 与 6 个 demo 数据集，隔离安装后 demo 通过 |
| README 命令在干净环境执行 | `python3 scripts/check_docs.py --execute` | 退出码 0，输出 `PASS 干净环境执行`；在临时仓库副本与独立 venv 中重跑 README 的安装/运行命令。无 Docker 的机器会跳过 Docker 块，必须在维护记录中注明跳过原因，不能记为 Docker 已验证 |
| MCP 客户端示例 | `python3 scripts/check_client_examples.py` | 退出码 0，输出 JSON 的 `status=pass`、`errors=[]`；Claude Desktop、VS Code、Cursor 三份示例的容器、命令、`--data` 参数与密钥扫描均通过 |

## 发布前检查

发布前按下列顺序执行。只有全部通过，才允许由维护者手动打标签、推送或创建 Release；本手册与仓库脚本都不会自动对外发布。

发布资产检查前，先把当前版本的候选资产放入 `dist/`，并确保 `dist/SHA256SUMS` 是本次构建生成的清单。不要把历史版本文件混入当前版本目录。

| 顺序 | 检查项 | 可执行命令 | 通过标准 |
|---|---|---|---|
| 1 | 完整门禁 | `python3 scripts/verify_all.py` | 退出码 0；14 个步骤全部 `PASS`，末行 `ALL PASS` |
| 2 | wheel 安装与 demo | `python3 scripts/verify_wheel_demo.py` | 退出码 0；6 个步骤全部 `PASS`，末行 `ALL PASS` |
| 3 | sdist 安装与 demo | `python3 scripts/verify_sdist_demo.py` | 退出码 0；5 个步骤全部 `PASS`，末行 `ALL PASS` |
| 4 | README 命令与 Docker | `python3 scripts/check_docs.py --execute --require-docker` | 退出码 0，输出 `PASS 干净环境执行`；Docker 块必须实际完成 build/run，不能跳过。发布机没有 Docker 时，先用 `python3 scripts/check_docs.py --execute` 跑非 Docker 部分，并在发布记录中写明 Docker 未验证，不得宣称已通过 |
| 5 | 发布审计 | `python3 scripts/release_audit.py` | 退出码 0；`dist/release_audit.json` 的 `local_release_ready=true`，所有 checks 均不为 `fail`，其中 `version_consistency`、`evidence_source_report`、`readme_links`、`secret_patterns` 必须为 `pass`；该命令会写 `dist/release_audit.json`、`dist/RELEASE_AUDIT.md` 并同步两份 SHA-256 清单 |
| 6 | Release 资产清单 | `python3 scripts/check_release_assets.py` | 退出码 0；JSON 的 `status=pass`，`checked` 与 `entries` 相等，`missing`、`mismatches`、`extra` 均为空，`audit_snapshot.status=pass` |

发布审计只证明“本地候选包可发布”，不替代 GitHub Actions 的 CI、`twine check` 或 Release 下载后的逐项复核。完整发布动作与资产清单见 [GitHub 发布清单](GITHUB_RELEASE_CHECKLIST.md)。

## 失败处理

- 每日检查失败：停止合并，先修契约漂移；不要用更新快照或放宽断言的方式让检查变绿。
- 每周完整门禁失败：按失败步骤分类定位，同一原因最多修 3 次；3 次仍失败则标记阻塞，不提交、不标记完成。
- 每月安装检查失败：先判断是打包成员、隔离环境还是包内 demo 数据问题；不要在仓库 `data/` 存在的情况下“手动补文件”掩盖缺失。
- 发布前检查失败：不得打标签、推送或创建 Release；环境缺少 Docker 或网络时只记录跳过，不能伪造通过。
- 任何检查都不得通过删除测试、跳过测试或修改断言来通过；只有确认测试本身写错时，才允许改测试并在提交说明中写明依据。

## 记录建议

每次维护至少记录：执行日期、执行的命令、退出码、失败步骤与修复摘要。每月与发布前检查还要记录 wheel/sdist 的文件名与 SHA-256，便于和 Release 资产对照。记录中不要写入密钥、个人路径或 PDF 原文。
