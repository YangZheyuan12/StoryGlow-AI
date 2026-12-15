# StoryGlow AI

StoryGlow AI（拾光故事 AI）是一款面向个人故事整理与分享的对话式写作工具。

用户讲述一段经历后，系统会通过少量追问补全关键信息，整理成可确认的故事卡，再生成可编辑、可复制的分享文案。

## 首版范围

- 对话式收集故事素材，最多追问 3 次
- 生成故事卡，并允许用户确认或修改
- 基于已确认信息生成成稿
- 使用 Dify 编排信息提取、追问、成稿和成稿检查
- 由后端控制流程状态、按钮规则和异常处理

## 技术架构

- `apps/web`：Vue 3 + Vite 手机网页前端
- `apps/api`：FastAPI + PostgreSQL 后端及 Agent Harness
- `dify`：Dify Workflow、提示词和输出格式
- `content`：内容规则、案例和人工评测材料
- `contracts`：前后端共享的接口说明与示例
- `docs`：架构、流程和技术决策

## 新电脑快速启动

前置条件是 Python 3.12 和 Git。只有使用 PostgreSQL 时才需要 Docker Desktop。以下
PowerShell 命令均从仓库根目录执行。

### 1. 安装后端依赖

```powershell
Copy-Item .env.example .env
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".\apps\api[dev]"
```

`.env.example` 不包含密钥。默认的 `memory + mock` 模式不需要 PostgreSQL、Dify
或网络服务。

### 2. 启动 API

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir apps/api --reload --port 8000
```

打开 `http://127.0.0.1:8000/docs` 查看 Swagger 接口页。在第二个终端运行固定演示：

```powershell
.\.venv\Scripts\python.exe apps/api/scripts/demo_mock_flow.py
```

脚本会校验“创建会话→两次回答→提前整理→修改故事卡→确认→生成短文”。

### 3. 启动手机网页

另开一个 PowerShell 窗口：

```powershell
Set-Location apps/web
Copy-Item .env.example .env.local
npm.cmd ci
npm.cmd run dev -- --host 0.0.0.0
```

电脑浏览器使用终端显示的 Local 地址；同一 Wi-Fi 下的手机使用 Network 地址。开发环境可把
Network 地址做成二维码扫码打开。手机的 API 请求由 Vite 同源转发到本机 FastAPI，因此只需
开放网页端口，不必把后端端口暴露到局域网；模型密钥始终留在服务端。

### 4. 运行验收

```powershell
Set-Location apps/api
..\..\.venv\Scripts\python.exe scripts/verify_delivery.py
..\..\.venv\Scripts\python.exe scripts/export_openapi.py --check
..\..\.venv\Scripts\python.exe -m ruff check .
..\..\.venv\Scripts\python.exe -m pytest -q
```

## 启用 PostgreSQL

确保根目录 `.env` 中的 `POSTGRES_PASSWORD` 与 `DATABASE_URL` 密码一致，并将
`STORAGE_BACKEND` 改为 `postgres`，然后执行：

```powershell
docker compose up -d postgres
Set-Location apps/api
..\..\.venv\Scripts\python.exe -m alembic upgrade head
..\..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

## 切换到 Dify

本地开发可以用内存存储，生产环境使用 PostgreSQL。发布团队的四分支统一工作流后，
在本地 `.env` 中填写该应用的 `DIFY_API_KEY`，清空四个任务专用密钥，再设置以下参数。

```dotenv
AGENT_BACKEND=dify
DIFY_WORKFLOW_MODE=four_branch
```

默认使用独立追问。旧版合并追问工作流需使用对应密钥和 `three_branch`。
模板默认启用模拟模式。线上配置、验证和回退见[阿里云部署说明](docs/deployment-aliyun.md)。
密钥只能保存在本地 `.env` 或部署平台密钥管理中，不得提交。Dify 暂时不可用
时，将 `AGENT_BACKEND` 改回 `mock` 并重启 API，前端接口不变。

更详细的后端说明位于 `apps/api/README.md`，汇报顺序和故障备案位于
`docs/demo-runbook.md`，前端边界位于 `apps/web/README.md`。

后端 CI 固定使用 mock Agent 跑完整对话和错误流程，并用临时 PostgreSQL 验证事务与并发
版本锁，不依赖 Dify 在线状态。所有接口响应都会返回请求 ID；结构化日志只记录请求 ID、
会话 ID、耗时和错误类型，不记录用户回答或故事正文。

## 协作方式

- `main` 保持可运行，功能通过短期分支和 Pull Request 合并。
- 前端主要修改 `apps/web`，Agent/后端主要修改 `apps/api` 与 `dify`。
- 内容同学主要修改 `content` 与 `dify/prompts`。
- 提交信息示例：`feat(web): add story card editor`、`feat(agent): validate Dify output`、`content: refine interview rules`。

## 当前资料

- `拾光故事AI_立项简报_讨论稿.docx`：项目立项简报
- `拾光故事AI_Dify技术方案与协作规范_简明版.docx`：面向全组的简明技术方案
- `拾光故事AI_Dify技术方案与协作规范.docx`：完整技术方案

## English name

**StoryGlow AI** combines “story” with the warm glow of remembered moments. The repository name is `storyglow-ai`.
