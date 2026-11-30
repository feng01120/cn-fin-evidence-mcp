# 安全说明

## 运行边界

`cn-fin-evidence-mcp` 是本地只读 MCP server。默认行为：

- 不主动联网；只有构建/抓取脚本会访问巨潮、东方财富或新浪。
- 读取 `FIN_EVIDENCE_DATA` 指向的 JSON 数据集和 `data/raw` 下的 PDF。
- 不包含账号、Cookie、API key 或云凭证。
- 工具调用写入本地 `data/audit.jsonl`，固定字段为 `time` / `tool` / `args` / `status` / `prev_hash` / `record_hash`；只记录工具名与参数摘要，不记录完整返回，并用 SHA-256 逐条串成哈希链。

## 审计日志字段边界

`args` 只保留可枚举的标量参数：股票代码、期间、报表、游标、`limit`、公告日、比率、指标、证据编号、声称值与容差。

- `items` 只记录逗号分隔的条件个数，不写用户输入的原文；其他自由文本最多保留 40 个字符。
- 含 `/`、`\`、`~` 等路径标记的参数统一写成 `<path>`，不保留个人目录、PDF 文件名或数据目录。
- 不写入 `data` / `evidence` / `meta` / `quality` 返回体，也不写页码、原文片段、`dataset_path`、`rows_file` 或完整请求。
- 写入边界由 `store.append_audit` 强制：出现白名单外字段直接拒绝，避免以后新增返回体字段时误落盘。
- `prev_hash` 与 `record_hash` 内部生成，调用方不能传入；新增的哈希字段不会改变上述参数摘要边界。

## 审计日志哈希链

每条新记录把 `time` / `tool` / `args` / `status` / `prev_hash` 按字段名排序、紧凑 UTF-8 JSON 序列化后计算 SHA-256，写入 `record_hash`。首条记录的 `prev_hash` 为 64 个 `0`，之后每条 `prev_hash` 指向上一条的 `record_hash`。

校验命令：

```bash
python3 scripts/verify_audit_log.py
```

完整哈希链退出 0；修改任一条已哈希记录、删除中间记录、插入未知字段或破坏 `prev_hash` 链接时退出 1，并输出 1-based 行号、`reason`、`expected` 与 `actual`。对 T21 之前写入、没有哈希字段的旧日志，默认会以 `LEGACY_RECORD` 拒绝；确认是迁移前本地日志时加 `--allow-legacy`，这些旧记录只作为未校验前缀，新链仍从 64 个 `0` 前驱重新开始。

边界必须说清：这是本地“防意外篡改/误编辑”的哈希链，不是签名或公证。拥有写权限的攻击者可以重算整段后缀；没有外部锚点时，最后一条记录被重写、尾部截断或整个文件替换都无法检测；旧格式前缀的内容也不受保护。它也不提供身份认证、访问控制或多进程并发写串行化。需要更强保证时，应把每日链头写入外部只追加存储或签名服务。

## 发布前删除运行时日志

`data/audit.jsonl` 可能包含查询的股票代码、期间和指标名，但不含页码、原文片段或个人路径。仓库与 Docker 构建均已忽略该文件，`scripts/release_audit.py` 的 `tracked_audit_log` 检查必须保持 pass。发布 Release、公开仓库或打包分发前应删除该文件，不要附在 Issue、日志包或演示材料中。

## 数据不是投资建议

所有数值以原始年报为准。结构化源只用于交叉核对，缺页码证据时不得视为 verified。数据再分发限制见 [`DATA_SOURCES.md`](DATA_SOURCES.md)。

## 报告漏洞

如果发现路径穿越、任意文件读取、注入或数据泄露问题，请通过 GitHub Security Advisory 私下报告，不要先开公开 Issue。首次响应目标为 72 小时内。
