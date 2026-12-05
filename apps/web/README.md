# 拾光故事 AI 前端

手机端故事引导原型，使用 Vue 3、Vite 和 JavaScript。用户可以填写基本资料、回答追问、核对故事卡，并编辑和复制短文。

## 本地启动

在仓库根目录执行：

```powershell
cd apps/web
npm.cmd ci
npm.cmd run dev
```

打开终端显示的 Local 地址。运行 `node --test` 检查模拟对话流程，运行 `npm.cmd run build` 生成 `dist/`。

## 模拟流程

默认使用浏览器内的模拟接口。可以从「退休后我开始跳舞」开始试用，回答一次追问，中途打开故事卡，再修改并确认细节。模拟短文由核对过的内容拼接。对话随页面刷新清空，只有勾选「在这台设备上记住」的基本资料会保存在浏览器里。

## 后端联调

- `.env.example` 是配置模板。启用联调环境时，将它复制为 `.env.local`，填写 `VITE_API_BASE_URL` 后重启 Vite。浏览器可以读取这个地址，Dify 和模型密钥保存在服务端。
- 真实 API 以仓库的 [OpenAPI 契约](../../contracts/openapi.json) 为准。原型的接口模块目前使用统一的 `/interactions` 路径和 `end` 状态。团队 API 按操作提供独立路由，完成状态为 `complete`，错误通过 `ErrorResponse` 返回。接入前需适配接口模块和页面状态。
- 联调时确认追问响应里的当前故事卡，以及编辑、确认和生成短文的调用顺序。基本资料上传、账号和跨设备保存留待后续对接。
- 提交时保留 `.env.example` 和 `.gitignore`。本机配置 `.env.local`、依赖目录 `node_modules/` 和构建产物 `dist/` 放在本地。
