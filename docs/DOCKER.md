# Docker 镜像

Dockerfile 位于仓库根目录：[`../Dockerfile`](../Dockerfile)。

构建并启动 stdio MCP 服务：

```bash
docker build -t cn-fin-evidence .
docker run -i --rm cn-fin-evidence
```

`docker run` 启动的是 stdio MCP 服务，需要由 MCP 客户端通过 stdin 发送 JSON-RPC 请求；它不是一次性命令行工具。

Docker 需要宿主机允许创建容器命名空间。受限环境（例如缺少 `CAP_SYS_ADMIN`）会出现 `unshare: operation not permitted`，此时请按主 README 的 `pip install -e .` 方式运行。镜像构建不在 `scripts/check_docs.py` 的干净 venv 检查中执行。
