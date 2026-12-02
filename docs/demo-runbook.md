# 拾光故事 AI 演示与交付手册

本手册用于新电脑验收和项目汇报。演示默认使用 `memory + mock`，不依赖 PostgreSQL、
Dify 或任何密钥；持久化和 Dify 模式在基础流程通过后再展示。

## 演示前检查

1. 按根目录 `README.md` 完成 Python 3.12 虚拟环境和 API 依赖安装。
2. 确认 `.env` 中使用 `STORAGE_BACKEND=memory` 和 `AGENT_BACKEND=mock`。
3. 在 `apps/api` 运行 `python scripts/verify_delivery.py`。
4. 运行 `python -m pytest -q`，并保留测试摘要作为汇报证据。

## 汇报顺序

### 1. 完整业务流程

前端页面完成接入后，先在网页中演示问答、故事卡和成稿。后端可独立使用固定
脚本复现同一流程：

```powershell
python scripts/demo_mock_flow.py
```

脚本依次执行：创建会话、两次回答、提前整理、修改故事卡、确认和生成短文。如需同时
演示 `complete` 状态，追加 `--complete`。

### 2. Swagger 接口与异常保护

打开 `http://127.0.0.1:8000/docs`，展示统一的 `ConversationResponse`、`request_id` 和
`expected_version`。然后演示两个可恢复异常：

1. 使用过期 `expected_version`，获得 `VERSION_CONFLICT`。
2. 在确认故事卡前请求成稿，获得 `ACTION_NOT_ALLOWED`。

响应中的 `X-Request-ID` 与错误体请求 ID 应一致，会话状态不应被失败请求改变。

### 3. 自动化验收和交付物

最后展示测试结果和以下交付物：

- `contracts/openapi.json` 及 `contracts/examples`。
- `dify/workflows` 中的四个版本化导出文件。
- `apps/api/migrations/versions` 中的 Alembic 迁移。
- `content/examples/retirement-dance.json` 固定匿名故事。
- `.github/workflows/api-ci.yml` 的 mock 与 PostgreSQL 自动验收。

## 演示故障备案

- Dify 不可用：切回 `AGENT_BACKEND=mock`，重启 API，前端合同不变。
- PostgreSQL 不可用：切回 `STORAGE_BACKEND=memory`，仅当前进程保留数据。
- 8000 端口被占用：使用其他端口启动，并向演示脚本传入 `--base-url`。
- 现场无网络：mock 演示不需要网络；提前安装依赖即可。
