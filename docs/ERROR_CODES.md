# 结构化错误码目录

本目录覆盖 `src/fin_evidence/server.py` 中全部 `_err(...)` 调用，当前共 20 个码。CLI 与 doctor 的数据目录入口复用同一个数据目录错误码。

所有工具错误都返回统一的四区块信封，不抛出未捕获异常：

```json
{
  "data": null,
  "evidence": [],
  "meta": {},
  "quality": {"status": "fail"},
  "error": {
    "code": "<code>",
    "message": "<message>",
    "<extra>": "<value>"
  }
}
```

- `quality.status` 默认为 `fail`；只有“指标存在但本期数值为空”的拒答降级为 `warning`。
- `error.code` 与 `error.message` 必定存在；其余键为下表的附加字段。
- 调用方应先检查 `error.code`，再决定重试、换参数或降级；`data=null` 不能当作数值 0。

## 错误码表

| 错误码 | 触发条件 | `quality.status` | 返回形状（`error` 附加字段） |
|---|---|---|---|
| `INVALID_CODE` | `_load` 入口收到的 `stock_code` 不是 6 位数字；`get_statement`、`get_ratio`、`get_evidence`（指标分支）、`verify_fact`、`get_source_comparison`、`get_quality_report` 均适用 | `fail` | `stock_code` |
| `INVALID_PERIOD` | `_load` 入口收到的 `period` 不是 4 位年份、`YYYY-MM-DD` 或 `YYYYQn` | `fail` | `period` |
| `INVALID_ANNOUNCE_DATE` | `announce_date` 非空但不是 `YYYY-MM-DD`；空字符串表示不筛选公告日 | `fail` | `announce_date` |
| `DATA_DIR_NOT_FOUND` | 数据目录不存在或不是目录；`list_companies` 与 CLI/doctor 的数据目录入口复用此码 | `fail` | `data_dir` |
| `DATASET_NOT_FOUND` | 数据目录存在，但 `(stock_code, period, announce_date)` 对应的数据集文件缺失 | `fail` | —（`message` 为文件缺失详情） |
| `DATASET_INVALID` | 数据集文件存在，但 `meta.json` / `facts.json` 等核心 JSON 无法解析或根节点类型不符（如 `meta.json` 不是对象、`facts.json` 不是数组）；工具或 `fin-evidence doctor` 返回结构化错误而不是崩溃 | `fail` | `dataset`（按公司/期间定位的工具给出 `stock_code/period`）、`file`（具体损坏文件名） |
| `INVALID_ARGUMENT` | 零参数工具 `list_companies` 收到额外实参 | `fail` | `arguments` |
| `INVALID_STATEMENT` | `statement` 不是 `合并资产负债表`、`合并利润表` 或 `合并现金流量表` | `fail` | — |
| `CURSOR_INVALID` | `cursor` 非规范非负整数字符串、数值超长无法解析，或偏移不小于当前结果行数；越界时 `total` 给出当前行数 | `fail` | `cursor`；越界时另有 `total` |
| `INVALID_LIMIT` | `limit` 不能转为整数，或小于 1；大于 200 会截断为 200，不报错 | `fail` | `limit` |
| `RATIO_NOT_FOUND` | 按 `ratio` 过滤后没有匹配的比率 | `fail` | `available` |
| `EVIDENCE_NOT_FOUND` | `evidence_id` 少于两段、对应数据集缺失，或数据集中找不到该证据编号 | `fail` | `evidence_id` |
| `MISSING_ARGUMENT` | `get_evidence` 没有 `evidence_id`，且 `stock_code`、`period`、`metric` 未同时提供 | `fail` | — |
| `METRIC_NOT_FOUND` | `get_evidence` 或 `verify_fact` 在数据集中找不到该指标 | `fail` | `metric`、`available` |
| `SUBJECT_MISMATCH` | 数值存在，但指标、报表归属或科目别名校验失败；拒绝返回或核对 | `fail` | `metric`、`item_raw`、`statement`、`subject_check`、`evidence_id` |
| `INVALID_TOLERANCE` | `tolerance` 不能转为浮点、不是有限数或为负数 | `fail` | `tolerance` |
| `NO_VALUE` | 指标存在但本期数值为空；拒绝核对并降级 | `warning` | `evidence_id` |
| `INVALID_CLAIM` | `claimed_value` 不能转为浮点或不是有限数 | `fail` | `claimed_value` |
| `SECOND_SOURCE_NOT_FOUND` | 数据集没有新浪第二源比对结果 | `fail` | — |
| `SOURCE_METRIC_NOT_FOUND` | 指定 `metric` 不在第二源比对结果中 | `fail` | `metric`、`available` |
