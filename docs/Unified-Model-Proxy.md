# 在网页切换模型

统一应用用同一个 Dify Key，后端按 task 调用分析、追问、写作和核查。保留原来的分应用配置兼容入口。切换模型不改变追问条件。

## 首次部署

1. 用含 PyYAML 的项目开发环境，在仓库根目录执行以下命令。输入是组员导出的原始 V3 单应用包，输出文件须不存在。两个包都放在仓库外。

```powershell
.venv/Scripts/python.exe apps/api/scripts/build_unified_proxy.py ../original.ifpkg ../proxy.ifpkg
```

2. 导入 proxy.ifpkg 为新应用。确认原有模型凭据和知识库绑定。将 Dify 环境变量 model_proxy_url 设为 https://你的后端域名/api/v1/internal/model-proxy/chat-completions 。确保 Dify 能访问此 HTTPS 地址，网关转发 Authorization 头，后端能在等待工作流返回时并发接受回调。云端不能用电脑的 localhost。发布应用。
3. 后端设置 AGENT_BACKEND=dify、DIFY_WORKFLOW_MODE=four_branch、DIFY_BASE_URL 和新应用的 DIFY_API_KEY。清空四个分任务 Key，包括进程或容器里的覆盖值。DIFY_TIMEOUT_SECONDS 建议设 120，检查反向代理超时。
4. 保留已有 MODEL_CONFIG_ENCRYPTION_KEY，换掉会使旧密钥无法解密。首次安装可用以下两行分别生成 Fernet 加密密钥和独立的 MODEL_PROXY_SIGNING_KEY。只在后端保存，所有实例共享并连接同一持久数据库。切勿提交密钥、运行日志、导出包或数据库。

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

5. 按部署模板设置 MODEL_PROVIDER_URLS，只允许可信的 HTTPS 接口根地址，用英文逗号分隔。开启 MODEL_PROXY_ENABLED=true，重启或重建后端。限制 Dify 日志权限，短期令牌与故事原文可能出现在运行记录里。

## 验收

- 系统模型走原生 LLM 节点。用新故事测试一轮，再到「我的」的大模型设置添加官方接口根地址、准确模型名和个人 Key。测试连接只验证后端能访问模型。
- 选择自定义模型，输入“我退休后第一次学骑车”。观察 Dify 分析及需要时的追问分支走 HTTP。再补充细节、整理故事、写故事并核查。对照网页用量与数据库 model_runs 的模型名和状态。评稿和重写按条件执行，各用独立令牌。切回系统模型再测。
- 若提示代理未开启，检查开关和签名密钥。若提示未使用所选模型，检查是否发布了适配包、实际 Key 和回调地址。不要把提供商 Key 写入 Dify 的任务输入。系统模型不需要代理，关闭前先把默认及当前故事切回系统模型。
- 外部模型收到提示词和故事上下文，请用获准的测试材料。代理通过提示词传递 JSON Schema，不能保证所有模型严格遵守。官方 DeepSeek 路径沿用 main 的策略，分析、追问、写作关闭思考，核查请求 low。不同型号仍需实测。

## 工作流维护

转换器依赖仓库中的 analyze-turn-v1.0.0.yml 模板。支持当前 V3 的四个主节点和三种可选评稿改写节点。使用原应用作为提示词来源，修改后重新转换、检查并发布，若新建应用则同步更新 Key。不要对适配包重复转换。新节点、Jinja、记忆或直接知识库上下文需人工检查绑定。网页单纯更换模型无需重新发布。
