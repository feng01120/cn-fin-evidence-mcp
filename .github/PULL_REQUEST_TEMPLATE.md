## 变更类型

- [ ] 修复证据回查或数据口径问题
- [ ] 新增或调整 MCP 工具契约
- [ ] 文档、模板或发布流程
- [ ] 重构（不改变公开行为）

## 变更说明

请说明问题、根因与改动范围。涉及公开工具名、返回区块、错误码或证据六元组时，必须明确列出兼容性影响。

## 验收

请粘贴实际执行的命令与关键输出，不要只写“测试通过”：

```bash
python3 -m unittest discover -s tests -v
python3 scripts/check_docs.py
python3 scripts/verify_all.py
```

- [ ] 未删除、未跳过、未放宽任何既有测试断言
- [ ] 新增能力带自动化测试，并覆盖失败路径
- [ ] 证据契约、页码、口径与拒答语义没有被削弱
- [ ] 文档中的安装与运行命令可直接执行

## 安全检查

- [ ] 不包含密钥、访问令牌、私钥、个人信息或完整 PDF
- [ ] 不把绝对路径、用户名或完整工具返回写进仓库
- [ ] 审计日志、临时数据与构建产物没有误提交
- [ ] 边界说明见 [SECURITY.md](https://github.com/feng01120/cn-fin-evidence-mcp/blob/main/SECURITY.md)

## 关联 Issue

Closes #
