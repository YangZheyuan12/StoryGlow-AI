# 云服务器统一模型配置

所有注册用户共用云服务器保存的一套大模型接口。浏览器不再读取或提交 API Key，也不提供模型切换和 token 用量界面；故事生成不设免费次数限制。Dify 仍负责工作流编排，后端用短期签名令牌代它调用服务器配置的 OpenAI-compatible 模型。

## 首次部署

1. 用含 PyYAML 的项目开发环境，在仓库根目录执行以下命令。输入是组员导出的原始 V3 单应用包，输出文件须不存在。两个包都放在仓库外。

```powershell
.venv/Scripts/python.exe apps/api/scripts/build_unified_proxy.py ../original.ifpkg ../proxy.ifpkg
```

2. 导入 proxy.ifpkg 为新应用。确认原有模型凭据和知识库绑定。将 Dify 环境变量 model_proxy_url 设为 https://你的后端域名/api/v1/internal/model-proxy/chat-completions 。确保 Dify 能访问此 HTTPS 地址，网关转发 Authorization 头，后端能在等待工作流返回时并发接受回调。云端不能用电脑的 localhost。发布应用。
3. 后端设置 AGENT_BACKEND=dify、DIFY_WORKFLOW_MODE=four_branch、DIFY_BASE_URL 和新应用的 DIFY_API_KEY。清空四个分任务 Key，包括进程或容器里的覆盖值。DIFY_TIMEOUT_SECONDS 建议设 120，检查反向代理超时。
4. 生成独立的 `MODEL_PROXY_SIGNING_KEY`。已有 `MODEL_CONFIG_ENCRYPTION_KEY` 可继续保留用于兼容历史数据，但共享模型的 Key 不写数据库。

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

5. 在服务器 `/opt/storyglow/app/.env.production` 中设置以下变量。`SYSTEM_MODEL_API_URL` 可写接口根地址，也可写完整的 `/chat/completions` 地址。不要把这些变量设置成 `VITE_*`，也不要提交实际 Key。

```dotenv
SYSTEM_MODEL_API_URL=https://api.deepseek.com/v1
SYSTEM_MODEL_NAME=deepseek-chat
# 首次部署可留空；留空时继续使用现有 Dify 模型
SYSTEM_MODEL_API_KEY=
SYSTEM_MODEL_JSON_MODE=true
SYSTEM_MODEL_TIMEOUT_SECONDS=120
MODEL_PROXY_ENABLED=true
MODEL_PROXY_SIGNING_KEY=替换为至少32字节的随机字符串
FREE_GENERATIONS_PER_DEVICE=0
```

6. 重建后端并检查健康状态。API Key 留空时，共享模型不会启用，服务继续使用现有 Dify 模型。填入 Key 后，URL 必须是 HTTPS 且模型名不能为空；代理开关也必须为 `true`，否则后端会拒绝启动，避免悄悄使用错误模型。

```bash
cd /opt/storyglow/app
docker compose --env-file .env.production -f compose.production.yml up -d --build
docker compose --env-file .env.production -f compose.production.yml ps
curl -fsS https://你的域名/health
```

以后启用共享模型时，只需编辑服务器上的环境文件，填写一项：

```dotenv
SYSTEM_MODEL_API_KEY=你的实际Key
```

然后重建 API 容器以重新载入环境变量（单纯 `restart` 不会载入新值）：

```bash
cd /opt/storyglow/app
docker compose --env-file .env.production -f compose.production.yml up -d --no-deps --force-recreate api
curl -fsS https://你的域名/health
```

## 验收

- 分别用管理员和普通账号各生成两篇故事，均应成功；`GET /api/v1/me/quota` 对所有账号返回 `unlimited: true`。
- 普通账号的「我的」页不应出现模型设置、API Key、token 或调用用量；讲故事页也不应出现模型选择器。
- 查看后端 `model_runs` 时应能看到共享模型名和调用状态，但 `model_config_id` 为空，避免伪造一个不存在的用户模型外键。
- 若提示代理未开启，检查开关和签名密钥；若没有走共享模型，检查 Dify 是否发布了代理适配包，以及回调 URL 是否指向当前后端。不要把提供商 Key 写入 Dify 输入或日志。
- 外部模型收到提示词和故事上下文，请用获准的测试材料。代理通过提示词传递 JSON Schema，不能保证所有模型严格遵守。官方 DeepSeek 路径沿用 main 的策略，分析、追问、写作关闭思考，核查请求 low。不同型号仍需实测。

## 工作流维护

转换器依赖仓库中的 analyze-turn-v1.0.0.yml 模板。支持当前 V3 的四个主节点和三种可选评稿改写节点。使用原应用作为提示词来源，修改后重新转换、检查并发布，若新建应用则同步更新 Key。不要对适配包重复转换。新节点、Jinja、记忆或直接知识库上下文需人工检查绑定。更换服务器中的模型地址、名称或 Key 后只需重建后端，无需重新发布网页。
