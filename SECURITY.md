# 安全说明

## 运行边界

`cn-fin-evidence-mcp` 是本地只读 MCP server。默认行为：

- 不主动联网；只有构建/抓取脚本会访问巨潮、东方财富或新浪。
- 读取 `FIN_EVIDENCE_DATA` 指向的 JSON 数据集和 `data/raw` 下的 PDF。
- 不包含账号、Cookie、API key 或云凭证。
- 工具调用写入本地 `data/audit.jsonl`，字段固定为 `time` / `tool` / `args` / `status`；只记录工具名与参数摘要，不记录完整返回。

## 审计日志字段边界

`args` 只保留可枚举的标量参数：股票代码、期间、报表、游标、`limit`、公告日、比率、指标、证据编号、声称值与容差。

- `items` 只记录逗号分隔的条件个数，不写用户输入的原文；其他自由文本最多保留 40 个字符。
- 含 `/`、`\`、`~` 等路径标记的参数统一写成 `<path>`，不保留个人目录、PDF 文件名或数据目录。
- 不写入 `data` / `evidence` / `meta` / `quality` 返回体，也不写页码、原文片段、`dataset_path`、`rows_file` 或完整请求。
- 写入边界由 `store.append_audit` 强制：出现白名单外字段直接拒绝，避免以后新增返回体字段时误落盘。

## 发布前删除运行时日志

`data/audit.jsonl` 可能包含查询的股票代码、期间和指标名，但不含页码、原文片段或个人路径。仓库与 Docker 构建均已忽略该文件，`scripts/release_audit.py` 的 `tracked_audit_log` 检查必须保持 pass。发布 Release、公开仓库或打包分发前应删除该文件，不要附在 Issue、日志包或演示材料中。

## 数据不是投资建议

所有数值以原始年报为准。结构化源只用于交叉核对，缺页码证据时不得视为 verified。数据再分发限制见 [`DATA_SOURCES.md`](DATA_SOURCES.md)。

## 报告漏洞

如果发现路径穿越、任意文件读取、注入或数据泄露问题，请通过 GitHub Security Advisory 私下报告，不要先开公开 Issue。首次响应目标为 72 小时内。
