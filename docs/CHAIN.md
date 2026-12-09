# 审计链与封印（v0.3.0）

## 为什么需要它

这个项目的硬规则是“每个数字都能回到年报页码”。但页码证据本身是**存在本机 JSON 里**的：

```
data/600519/2025-12-31/2026-04-17/facts.json
  {"metric": "cash", "value": 51690610946.5, "page": 56,
   "snippet": "货币资金 1 51,690,610,946.50", "bbox": {...}}
```

只要有人把 `value` 改掉、`page` 保留，工具依然会带着“第 56 页”的页码把这个假数字
返回给 AI——**证据链变成了伪证链，而调用方看不出来**。

v0.3.0 要挡的就是这一层。

## 两层结构

### 1. 审计链（`audit.jsonl`）

每次工具调用追加一条记录，记录之间用哈希串起来：

```
entry_n.hash = H( entry_{n-1}.hash ‖ canonical(payload) )
entry_1.prev = "0"*64   （genesis）
```

`canonical` 是键升序、无空格、保留中文的 JSON 字节，并把整数值浮点归一
（`1` 与 `1.0` 视为同一个数，否则 PDF 抽取和接口返回会算出两种摘要）。

验链时逐条重算，遇到第一个断点就停下并说明原因：

| reason | 含义 |
| --- | --- |
| `hash_mismatch` | 这条记录的内容被改过 |
| `prev_mismatch` | 这条记录的指针与前一条的 hash 不接 |
| `seq_gap` | 序号不连续（中间被删了一条） |
| `malformed_line` | 链中间出现无法解析的行 |
| `legacy_after_chain` | 链之后又拼进旧格式记录 |
| `unknown_alg` | 算法字段被改成了不认识的取值 |
| `key_missing` | 链是 HMAC 签的，但当前环境没有密钥 |

### 2. 封印（`data/_chain/seal.json`）

无密钥的 sha256 链有一个天生的盲区：**改得动**。攻击者删光重写、从 genesis
一路重算，链自身仍然自洽。所以还需要一个链外锚点：

```json
{
  "version": 1, "alg": "sha256", "keyed": false,
  "entries": 23, "head": "215f0d76…", "head_prev": "…",
  "legacy": {"count": 0, "digest": "…"},
  "datasets": {"600519/2025-12-31/2026-04-17": "3f2a…"},
  "sealed_at": "2026-12-08T21:42:00+08:00"
}
```

封印记录的是“第 N 条记录的 hash 是什么”和“每份数据集当时的指纹”。于是：

- **重写整条链** → 第 N 条的 hash 变了 → `seal_head_mismatch`
- **删掉尾部记录** → 链长度小于 N → `entries_rolled_back`
- **改过任何一行事实**（数值、页码、片段、bbox、来源 PDF 的 sha256）→ 数据集指纹变了 → `dataset_changed`
- **改旧格式前缀**（v0.2.x 留下的无链记录）→ 前缀摘要变了 → `legacy_tampered`

封印之后继续追加记录是**正常的**（每次工具调用都会追加），所以校验的不是
“当前 head 等于封印 head”，而是“封印里那条记录是否仍是链上同一位置的那一条”。

## 启用 HMAC（可选）

```bash
export FIN_EVIDENCE_CHAIN_KEY='<你的口令>'
fin-evidence --data data chain status
```

密钥一上，链和封印都会用 `hmac-sha256`，没有口令就无法重算，也就无法重写。
代价是：口令丢了，历史链就验证不了（`key_missing`），所以别把它和 `data/` 放在一起。

## 用法

```bash
fin-evidence --data data chain seal      # 建封印（构建/导入数据后跑一次）
fin-evidence --data data chain status    # 体检：链 + 封印 + 数据集指纹
fin-evidence --data data chain status | jq .overall
```

MCP 侧新增一个只读工具：

```
get_chain_status() -> data/evidence/meta/quality 四区块
  data.overall: pass | unsealed | empty | key_missing | fail
  data.reasons: [...]
  data.anchor.datasets_changed: [...]
```

## v0.3.1 的双链兼容

v0.3.1 合入旧版 `prev_hash/record_hash` 审计链后，`store.append_audit()` 写出的每条记录会同时带两套字段：

- `prev_hash` / `record_hash`：旧版 `fin-evidence audit verify` 使用；
- `seq` / `prev` / `hash` / `record`：v0.3.0 的 `chain status` 与 `seal` 使用。

旧日志不重写，作为 legacy 前缀单独锚定；新记录从 `seq=1` 开始继续追加。这样升级后不需要迁移历史审计文件，旧校验器与新封印可以并存。`hashchain.append()` 直接调用时也会补写兼容字段。

## 状态语义

| overall | 含义 |
| --- | --- |
| `pass` | 链连续、封印对得上、数据集未被改动 |
| `unsealed` | 链是好的，但还没建封印（只防误改，不防重写） |
| `empty` | 既没有链也没有封印 |
| `key_missing` | HMAC 链，但当前进程没有密钥 |
| `fail` | 见 `reasons` |

## 边界（写清楚，免得被当成万能的）

- **不防“建封印之前就改过”**：封印只锚定它被创建那一刻的状态。历史数据要可信，
  得回到原始 PDF 重新构建一次，或者把封印提交进 git、发到 Release 资产里。
- **不防有写权限的人在封印后又改数据并重建封印**：那需要把封印同步到外部（git 提交、
  对象存储、另一台机器）。`FIN_EVIDENCE_CHAIN_KEY` 能让这一步变成“没有口令做不到”。
- **不加密**：链只保证“改过能发现”，不保证“看不到内容”。
- **不覆盖 `data/raw/` 的 PDF 本体**：只覆盖 `meta.source_sha256` 声明的摘要，PDF 文件
  本身是否被替换，需要拿 Release 资产里的原始文件比对。
- **审计日志会增长**：一条一次工具调用，正常使用每天几百条，没有轮转需求；真要归档，
  归档前跑一次 `seal`。
