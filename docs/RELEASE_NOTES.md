# v0.3.0 Release Notes

发布日期：2026-12-08

GitHub：https://github.com/feng01120/cn-fin-evidence-mcp
Release：https://github.com/feng01120/cn-fin-evidence-mcp/releases/tag/v0.3.0

## 一句话

证据链再补一层：**每次工具调用上链，每份数据集封指纹**。数字被改过、页码被换过、审计被删过，
`chain status` 都能指出是第几条、哪一份数据——而不是笼统地说“校验失败”。

## 为什么现在做这个

v0.2.4 的门禁能保证“没证据就拒答”，但证据本身是磁盘上的 JSON。
把 `facts.json` 里的 `value` 改掉、`page` 保留，工具照样会带着真实页码把假数字返回给 AI。
对一份要给金融从业者用的工具来说，这是比幻觉更隐蔽的问题：**幻觉能被质疑，伪证不能。**

## 变更

- **新增 `src/fin_evidence/hashchain.py`**
  - 确定性序列化 `canonical()`：键升序、无空格、保留中文，整数值浮点归一（`1` 与 `1.0` 同摘要）。
  - 审计链：`entry_n.hash = H(entry_{n-1}.hash ‖ canonical(payload))`，首条 prev 为 64 位 0。
  - `verify()` 逐条重算，在第一个断点停下并给出 `seq` 与原因：`hash_mismatch` / `prev_mismatch` /
    `seq_gap` / `malformed_line` / `legacy_after_chain` / `unknown_alg` / `key_missing`。
  - 旧格式前缀不重写历史：v0.2.x 的扁平审计行单独算 `legacy.digest`，被改一样能发现。
  - `append()` 追加前先验链，**断链之上拒绝写入**，否则“断在哪里”永远说不清。
  - 封印 `seal()`：写 `data/_chain/seal.json`，锚定条目数 N、第 N 条 hash、旧格式前缀摘要、
    每份数据集指纹；封印动作本身也上链。
  - 数据集指纹覆盖 `meta/facts/rows/ratios/checks` 与 `meta.source_sha256`——改一个页码、一个片段、
    一个 bbox，或换掉源 PDF，都会变。
  - `status()` 判定的是“封印里那条记录是否仍是链上同一位置的那一条”，所以封印之后继续追加
    是正常的；能抓的是**回滚**（删尾部）与**重写**（从头重算）。
  - 可选 HMAC：`FIN_EVIDENCE_CHAIN_KEY` 一设，链与封印都改用 `hmac-sha256`，没口令就重算不出来。
- **CLI**
  - `fin-evidence --data data chain seal`：建封印。
  - `fin-evidence --data data chain status`：体检，`overall` ∈ `pass / unsealed / empty / key_missing / fail`，非 pass 退出码为 1。
- **MCP**
  - 新增只读工具 `get_chain_status()`，返回 `data / evidence / meta / quality` 四区块，
    `data.anchor.datasets_changed` 直接列出被改过的数据集路径。
- **审计日志**
  - `store.append_audit()` 改为写入链（`seq / prev / hash / alg / time / record`），
    旧扁平格式继续可读，不破坏已有部署。
- **测试**
  - 新增 `tests/test_hashchain.py` 23 项：确定性序列化、链自洽、值篡改定位、指针篡改、
    删中间条、换序、坏行、旧格式前缀保护与隔离、HMAC 缺钥/错钥、封印签名、
    整链重写、尾部回滚、封印后追加仍有效、数据集指纹变更。
  - 全量 75 / 75 通过（原 52 项未改动）。
- **文档**
  - 新增 `docs/CHAIN.md`：设计、状态语义、启用 HMAC、边界（不防“建封印前已改”、
    不防“有写权限者改完再重封印”、不加密、不覆盖 `data/raw/` 的 PDF 本体）。
  - README 增加“证据被改过？审计链与封印”一节与篡改-报错对照表；路线图 v0.3.0 标记完成。

## 升级注意

- 老部署第一次跑 `chain status` 会得到 `unsealed`（链是好的但还没封印），这是**预期**的；
  跑一次 `chain seal` 即可。
- 已有 `audit.jsonl` 的旧记录不会被打散或丢弃，作为 `legacy` 前缀继续参与校验。
- 若无密钥链已被改过，封印只能证明“现在和封印时不一样”，指不出具体改了哪一条——
  这时链自身会指出断点序号，两者配合看。

## 发布清单

- 源码：`src/fin_evidence/hashchain.py`、`cli.py`、`server.py`、`store.py`
- 测试：`tests/test_hashchain.py`
- 文档：`docs/CHAIN.md`、`README.md`、`docs/RELEASE_NOTES.md`（本文件）
- 版本：`pyproject.toml` / `fin_evidence.__version__` → 0.3.0
