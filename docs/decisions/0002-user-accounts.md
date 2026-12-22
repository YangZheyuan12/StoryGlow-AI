# 0002 — User accounts

Status: Accepted

## Decision

1. **登录方式：自定义用户名 + 密码。** 不做手机验证码、邮箱和微信登录。
2. **目标人群：内部测试。** 注册需要 `REGISTRATION_INVITE_CODE`（留空则不校验）。
3. **社区页展示真实用户发布的故事**。只要已经生成成稿就允许发布；字数和内容核查结果仅作修改建议，不作为社区发布门槛。
4. **账号注销与数据导出都做。** 导出为 JSON 下载；注销需重新输入密码，并级联删除会话、
   聊天记录、故事卡、草稿、发布的故事和登录令牌。

## Schema

| Table | Purpose |
| --- | --- |
| `users` | `username`（唯一，小写）、`password_hash`、`display_name`、`age_range`、`gender`、`hobbies` |
| `user_sessions` | `token_hash`（SHA-256，唯一）、`expires_at`，30 天有效期 |
| `published_stories` | 每个会话最多一条（`conversation_id` 唯一），作者来自会话所有者 |
| `conversations.user_id` | 可空外键；历史数据为 NULL，新会话继承账号资料 |

## Security choices

- 密码用标准库 `hashlib.scrypt`（N=2^14, r=8, p=1，16 字节随机盐），格式 `scrypt$N$r$p$salt$hash`。
  没有新增依赖。
- 令牌是 32 字节随机串，数据库只存 SHA-256，泄露数据库也拿不到可用的令牌。
- 用户名不存在时也做一次哈希校验，避免用响应时间探测账号。
- 连续 5 次登录失败锁定 15 分钟（`TOO_MANY_ATTEMPTS`）。
- 非本人访问会话返回 `404 CONVERSATION_NOT_FOUND`，与不存在的 ID 无法区分。
- 日志和接口响应都不包含密码、哈希或令牌。

## API

见 `contracts/conversation-api.md` 的 Authentication 一节。账号相关端点：
`/api/v1/auth/{register,login,logout}`、`/api/v1/me`、`/api/v1/me/{conversations,export,delete}`、
`/api/v1/community/stories`、`/api/v1/conversations/{id}/publish`。

## Deferred

找回密码、多设备会话管理、角色权限、社区点赞评论的持久化、内容审核，
以及 `AUTH_REQUIRED=false` 的本地无鉴权演示模式在正式部署中必须关闭。
