# 拾光故事 AI 前端

手机端故事引导原型，使用 Vue 3、Vite 和 JavaScript。用户可以填写基本资料、回答追问、核对故事卡，并编辑和复制短文。

## 本地启动

先在仓库根目录启动 FastAPI，再打开一个终端执行：

```powershell
cd apps/web
Copy-Item .env.example .env.local
npm.cmd ci
npm.cmd run dev -- --host 0.0.0.0
```

电脑使用终端显示的 Local 地址，同一 Wi-Fi 下的手机使用 Network 地址。把 Network 地址生成二维码即可在手机扫码访问。开发服务器会把 `/backend` 请求同源转发到本机 `127.0.0.1:8000`，手机不需要直接访问后端端口。运行 `node --test tests/mock.test.js` 检查模拟对话流程，运行 `npm.cmd run build` 生成 `dist/`。

## 模拟流程

默认使用浏览器内的模拟接口。可以从「退休后我开始跳舞」开始试用，回答一次追问，中途打开故事卡，再修改并确认细节。模拟短文由核对过的内容拼接。对话随页面刷新清空，只有勾选「在这台设备上记住」的基本资料会保存在浏览器里。

## 后端联调

- `.env.example` 是配置模板。复制为 `.env.local` 后，网页通过 `/backend` 同源代理连接本机 FastAPI；清空 `VITE_API_BASE_URL` 则回到浏览器 Mock。后端地址可通过 `STORYGLOW_API_TARGET` 调整，修改配置后需要重启 Vite。
- 接口模块已经按仓库的 [OpenAPI 契约](../../contracts/openapi.json) 适配创建会话、回答、提前整理、修改/确认故事卡、生成/重新生成短文和完成故事等独立路由。
- 创建会话会把年龄段、性别和爱好发送给后端；后端返回的 `messages` 是对话记录的唯一来源。
- 当前会话 ID 保存在浏览器 `sessionStorage`，刷新页面会通过 GET 接口恢复消息和状态。
- 「跳过这题」调用后端 `/skip` 状态迁移，不再伪造成一条用户回答。
- 页面使用后端的 `question`、`review`、`draft`、`complete` 状态，写操作携带请求 ID 和版本号；遇到版本冲突时会读取最新状态，临时网络错误允许保留内容后重试。
- 登录后的基本资料、故事和模型设置由后端按账号保存；浏览器 Mock 模式仍只保存在本机。
- 「我的」页面可以保存多个 OpenAI Chat Completions 兼容模型、测试连接、设置默认项，并查看账号最近调用及 Token 用量。API Key 只提交给 FastAPI，读取时仅显示脱敏提示。
- 写故事页面可为当前会话选择系统模型或任一已启用的个人模型；选择随会话保存，刷新后仍会恢复。
- 浏览器可以读取 API 地址，但 Dify 和模型密钥只能保存在 FastAPI 服务端，不能写入任何 `VITE_` 环境变量。

生产部署时也建议保持同源：让托管平台或反向代理把 `/backend/*` 转发到 FastAPI，并移除 `/backend` 前缀。这样二维码始终只有一个 HTTPS 网页地址。
- 提交时保留 `.env.example` 和 `.gitignore`。本机配置 `.env.local`、依赖目录 `node_modules/` 和构建产物 `dist/` 放在本地。

## 通过 NATAPP 对外演示

- 隧道只映射前端端口（dev 为 5173，preview 为 4173），不要映射后端 8000。
- 域名不是 `*.natappfree.cc` 时，在 `.env.local` 设置 `STORYGLOW_ALLOWED_HOSTS=your.domain.com`（逗号分隔）。
- 长时间演示建议使用构建产物：`npm.cmd run build` 后执行 `npm.cmd run preview -- --host 0.0.0.0`。
- 后端须同时运行，且 `APP_ENV` 非 development 时 `/docs` 默认关闭。

## 测试

```powershell
npm.cmd test            # 单元测试（Mock 数据）
npm.cmd run test:e2e    # 端到端：自动启动隔离的内存后端 + 构建后的前端，用本机 Edge 驱动
```

端到端覆盖：登录墙与错误提示、注册并发布故事、另一账号在社区看到它、刷新后数据保留、
导出 JSON、密码错误不注销、密码正确后永久删除，以及添加多模型、密钥脱敏、连接失败提示、
会话模型选择与刷新恢复。不会触碰开发数据库。
没有 Edge 时设置 `E2E_CHANNEL=chromium` 并执行 `npx playwright install chromium`。
