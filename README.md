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

- `apps/web`：Next.js + TypeScript 前端
- `apps/api`：FastAPI + PostgreSQL 后端及 Agent Harness
- `dify`：Dify Workflow、提示词和输出格式
- `content`：内容规则、案例和人工评测材料
- `contracts`：前后端共享的接口说明与示例
- `docs`：架构、流程和技术决策

## 本地启动 PostgreSQL

```bash
copy .env.example .env
docker compose up -d postgres
```

后端和前端的具体启动方式分别记录在 `apps/api/README.md` 和 `apps/web/README.md`。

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
