# StoryGlow 阿里云部署

当前生产拓扑用于在现有宝塔服务器上与其他项目共存：

- 宝塔 Nginx 负责 `storyglow.bond` 的 HTTPS、静态前端和 `/backend/` 反向代理。
- FastAPI 运行在 Docker 中，只绑定宿主机 `127.0.0.1:18000`。
- PostgreSQL 运行在同一 Compose 网络中，不映射宿主机端口。
- 数据保存在 Docker 命名卷 `storyglow_postgres_data`。
- 首次上线使用 `AGENT_BACKEND=mock`，填写四个 Dify Key 后再切换为 `dify`。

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

在 `.env.production` 中填写：

- `DIFY_ANALYZE_TURN_API_KEY`
- `DIFY_COMPOSE_QUESTION_API_KEY`
- `DIFY_WRITE_DRAFT_API_KEY`
- `DIFY_VERIFY_DRAFT_API_KEY`

然后将 `AGENT_BACKEND=dify`，重新创建 API 容器并完成一次真实流程联调。
