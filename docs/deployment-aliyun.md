# StoryGlow 阿里云部署

当前生产拓扑用于在现有宝塔服务器上与其他项目共存：

- 宝塔 Nginx 负责 `storyglow.bond` 的 HTTPS、静态前端和 `/backend/` 反向代理。
- FastAPI 运行在 Docker 中，只绑定宿主机 `127.0.0.1:18000`。
- PostgreSQL 运行在同一 Compose 网络中，不映射宿主机端口。
- 数据保存在 Docker 命名卷 `storyglow_postgres_data`。
- 模板默认使用 `AGENT_BACKEND=mock`，启用 Dify 后默认走四分支独立追问。

## 构建与启动

前端构建时显式指定同源 API 前缀：

```powershell
$env:VITE_API_BASE_URL = "/backend"
npm --prefix apps/web run build
```

服务器应用目录为 `/opt/storyglow/app`，生产环境文件为
`/opt/storyglow/app/.env.production`。以 `deploy/production.env.example` 为模板，至少替换
数据库密码和注册邀请码，然后执行：

```sh
cd /opt/storyglow/app
docker compose --env-file .env.production -f compose.production.yml up -d --build
docker compose --env-file .env.production -f compose.production.yml ps
curl --fail http://127.0.0.1:18000/health
```

中国大陆服务器可以在 `.env.production` 设置
`PYPI_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/` 加速首次镜像构建。

Compose 会先等待 PostgreSQL 健康，再执行 Alembic 到最新版本；迁移成功后才启动 API。

## HTTPS

首次签发证书时先启用 `deploy/nginx/storyglow.bootstrap.conf`。确认 HTTP 可访问后，通过
Certbot 的 Docker 镜像签发 `storyglow.bond` 和 `www.storyglow.bond` 证书，再替换为
`deploy/nginx/storyglow.bond.conf`。`deploy/renew-certificate.sh` 可加入 root 的每日 cron，
用于自动续期并安全重载宝塔 Nginx。

## 数据备份

命名卷能保证容器重建不丢数据，但不能代替备份。服务器通过
`deploy/backup-postgres.sh` 每日执行 `pg_dump -Fc`，在 `/opt/storyglow/backups` 保留
14 天；仍应定期把备份复制到服务器之外，并验证恢复流程。

## 切换 Dify

1. 在 Dify 导入团队的四分支独立追问工作流，配置模型并绑定追问策略库和写作样本库。发布后取得该应用的 API Key。
2. 在服务器更新项目代码，保留现有 `.env.production` 中的数据库、邀请码和其他部署配置。只在首次部署时从模板创建该文件。Git 推送不会改写服务器配置。
3. 更新以下变量，将占位符替换为实际密钥。四个任务专用密钥会覆盖统一密钥，使用统一工作流时应留空。旧三分支部署升级前需显式设为 `three_branch`，直到切换到新版应用。

```dotenv
AGENT_BACKEND=dify
DIFY_WORKFLOW_MODE=four_branch
DIFY_WORKFLOW_VERSION=1.0.0
DIFY_API_KEY=<已发布应用的密钥>
DIFY_ANALYZE_TURN_API_KEY=
DIFY_COMPOSE_QUESTION_API_KEY=
DIFY_WRITE_DRAFT_API_KEY=
DIFY_VERIFY_DRAFT_API_KEY=
```

4. 按上方“构建与启动”重新构建、启动并检查健康状态。若前端有更新，将构建出的 `apps/web/dist/` 内容同步到 Nginx 静态站点目录。只修改服务器配置时，可以在服务器项目目录执行以下命令。

```sh
docker compose --env-file .env.production -f compose.production.yml up -d --no-deps --force-recreate api
docker compose --env-file .env.production -f compose.production.yml logs --tail=100 api
```

5. 确认启动日志含 `agent_backend=dify` 和 `workflow_mode=four_branch`。通过域名新建测试故事，素材不足时应依次看到 `analyze_turn` 和 `compose_question`。从故事卡点击“继续聊聊”应单独调用 `compose_question`。生成时应先后调用 `write_draft`、`verify_draft`。用 `workflow_run_id` 对照目标应用的运行记录，确认实际使用的发布版本。

回退到合并追问时，将模式改为 `three_branch` 并换回对应应用的密钥，再重建 API 容器。临时模拟可设 `AGENT_BACKEND=mock`。不要提交实际环境文件、在前端设置 Dify 密钥或分享含密钥的截图。
