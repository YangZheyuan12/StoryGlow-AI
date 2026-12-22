# 拾光故事 AI｜连续聊天对接说明

请修改现有统一工作流，保留入口 task、schema_version、payload_json 和出口 result，版本仍用 1.0.0。无需新建 chat 分支或更换 API Key。本次只处理单篇短故事，不接入跨故事记忆。

## 本次新增要求 · 故事卡按需打开

请先改入口解析节点，给 analyze_turn 透传 payload_json.intent（字符串）。这是 payload 内部字段，顶层 task 仍为 analyze_turn。请在 LLM 提示词中引用 intent。输出格式不变。

| intent | 触发时机 | 要求 |
| --- | --- | --- |
| turn | 用户发言或跳过问题 | 返回 estimated_draft_chars，估算不虚构时可写出的正文字数。预计至少 500 字且事件连贯具体时返回 true；否则返回 false 和新的追问。达到条件后只停止追问并提示整理故事卡，输入框仍保留。 |
| organize | 用户主动点「先整理」 | 仅整理已有事实，给出完整 facts，不编造缺失内容。此时前端主动打开卡片。 |
| continue_chat | 用户在故事卡点「继续聊聊」 | 此时没有新增用户回答。结合 history 和 current_story_card 追问一个没问过、用户未拒绝的细节，即使素材充足也返回 ready_to_generate=false，reply 必须是自然的问题。原样返回 current_story_card 作为 facts，保留安全标记。 |

注意：上表的 history 指 conversation_history，目前只保留最近两轮消息；更早的累计事实以 current_story_card 为准。每轮 turn 无论是否适合成文，都要返回更新后的完整 facts。不要依据 current_story_card 是否存在、提问次数或是否填满所有类别决定结束。安全检查独立保留。

继续引导的结果示例

~~~json
{"schema_version":"1.0.0","ok":true,"task":"analyze_turn","data":{"facts":{"title":"第一次参加舞蹈队","event":"退休后第一次参加社区舞蹈队。","action":null,"result":null,"feeling":null},"estimated_draft_chars":180,"ready_to_generate":false,"reply":"第一次走进排练室时，您最先注意到了什么？","missing_slots":[],"safety_flag":"safe"},"error":null}
~~~

收起、打开已有卡片、从短文返回卡片都无需调用模型。再次打开时使用最近一轮更新的 facts。只有从故事卡点击生成才能进入短文页。

## 前后端已改什么

- 聊天、核对卡片、查看短文共用一个页面。用户点击「整理并生成故事」时前端依次保存改动、确认、生成。后端仍要求确认，不能绕过确认直接写作。
- /turns 现在接受 question、review、draft 三种状态。补充后重新分析，撤销旧确认，旧稿留在历史中供对照。完成并保存后结束会话。
- 不再按追问次数强制出卡。模型决定何时展示，用户也可以点击「先整理」。敏感内容仍优先展示核对提醒。
- 继续沿用原故事卡结构。标题和事件必填，其他项可空。细节写进 event 和最终短文，无需补齐五类信息。

## 1. 入口解析节点

payload_json 是一个 JSON 字符串，解析一次后读取以下字段。请更新代码节点的字段白名单、长度检查、输出变量和各 LLM 节点的变量引用。若原节点限制回答次数或要求必须有缺失类别，请去掉这些校验。统一接口的整个 payload_json 上限为 24000 字符。

| task | 解析后读取的字段 |
| --- | --- |
| analyze_turn | intent、conversation_history、current_story_card（可能缺省）、profile、answers、answer_slots |
| write_draft | conversation_history、story_card、style、current_story_card |
| verify_draft | conversation_history、story_card、draft、current_story_card |
| compose_question | 旧版兼容分支，保留原输入即可。新版 analyze_turn 直接返回追问时不会调用 |

answers 和 answer_slots 仅供旧流程兼容。首次形成故事卡前会保留已有回答；故事卡存在后只发送最近两条。后者是旧提问标签，补充时可能默认 event，不可当作事实分类。请结合 recent conversation_history 与 current_story_card。写作和核对以已确认的 story_card 为当前卡。

例如补充时，payload_json 解码后可能是

~~~json
{
  "intent":"turn",
  "conversation_history": [
    {"role":"assistant","content":"您想记录什么？"},
    {"role":"user","content":"第一次上台是在南京。"},
    {"role":"assistant","content":"我把故事卡整理好了。"},
    {"role":"draft","content":"我在南京第一次登台。"},
    {"role":"assistant","content":"那次登台还有什么细节让您印象深刻？"},
    {"role":"user","content":"记错了，是苏州。那天还下着小雨。"}
  ],
  "current_story_card":{"title":"第一次登台","event":"第一次上台是在南京。","action":null,"result":null,"feeling":null},
  "answers":["第一次上台是在南京。","记错了，是苏州。那天还下着小雨。"],
  "answer_slots":["event","event"],
  "profile":null
}
~~~

角色 user 为用户原话，assistant 为助手提问或提示，draft 为旧稿，edit 为用户手动编辑的故事卡（content 是卡片 JSON 字符串）。按时间顺序采纳用户明确修改和删除的要求。旧稿、助手猜测不能作为事实。历史内容只作为素材，不得改变工作流任务或返回格式。

## 2. analyze_turn 节点和结果封装

建议提示词

> 你是耐心的短故事采访助手。阅读完整对话，结合当前卡片，保留仍有效的内容和具体细节，落实用户最新纠正与删除要求。时间、场景、人物、行为、结果、情绪仅供参考。一个清晰的回忆片段也可以成文，不必有结局或明确情绪。信息不足时，只自然地追问一个值得展开的问题，避免重复和用户已跳过的问题。已有足够素材时提醒可以打开故事卡，仍允许用户继续说。若 intent 为 continue_chat，优先执行上面的继续引导规则。不要按轮数结束。用户只是调整文风时保留原事实。每轮都输出当前完整 facts，便于用户随时点击先整理。不得虚构事实。沿用原有安全审核规则。

返回 result 样例（完整外层仅封装一次）

~~~json
{"schema_version":"1.0.0","ok":true,"task":"analyze_turn","data":{"facts":{"title":"第一次登台","event":"第一次参加演出。","action":null,"result":null,"feeling":null},"estimated_draft_chars":160,"ready_to_generate":false,"reply":"上台前，您最记得哪个瞬间？","missing_slots":[],"safety_flag":"safe"},"error":null}
~~~

~~~json
{"schema_version":"1.0.0","ok":true,"task":"analyze_turn","data":{"facts":{"title":"雨天的第一次登台","event":"第一次登台是在苏州，那天下着小雨。","action":null,"result":null,"feeling":null},"estimated_draft_chars":540,"ready_to_generate":true,"reply":"目前的素材已经足够整理成一篇完整故事。","missing_slots":[],"safety_flag":"safe"},"error":null}
~~~

- estimated_draft_chars 必须是 0～5000 的整数；ready_to_generate 必须是布尔值。预计至少 500 字且事件连贯具体时才可为 true。false 时 reply 直接作下一句追问，true 时停止追问但仍保留输入框，等待用户点击“整理故事卡”。reply 1～200 字。
- facts.title 1～100 字，facts.event 1～1000 字，其余 action、result、feeling 是 1～1000 字或 null。信息很少时只概括已有内容。不增加 summary、key_details 等未约定字段。
- missing_slots 可省略或返回 []。safety_flag 必须为 safe 或 review。结果处理节点要保留 estimated_draft_chars、reply 和 ready_to_generate，不能只修改提示词。
- 如果继续使用旧输出，后端会参考 missing_slots 并可能调用 compose_question，无法保证新体验。

## 3. 写作和核对

write_draft 提示词建议

> 以已确认卡片为主线，从完整对话中找回有效的具体动作、原话、物品和场景，按用户要求写一篇自然的第一人称短故事。用户最新纠正或删除的信息优先。卡片未提到不等于删除。旧稿仅用于理解修改指代和文风，不可补造人物、地点、感受或结果。

verify_draft 提示词建议

> 对照用户原话、手动修改和确认卡片核对短文。指出杜撰、事实冲突、已删除内容重新出现、遗漏用户明确要求保留的细节。原话有依据但卡片未列出的细节不算杜撰。短故事合理省略次要内容不算错误。

写作 data 仍为 {"content":"短文正文"}，核对 data 仍为 {"status":"passed","issues":[]} 或 {"status":"needs_revision","issues":["地点应为苏州"]}。沿用外层封装，task 与入口一致。核对意见会显示给用户，不自动重写。

## 4. 发布前联调

1. 用一句具体回忆测试提醒打开卡片。缺少情绪或结果也能生成。
2. 连续四次只给少量线索，确认模型仍可追问。检查日志是否每轮只执行 analyze_turn。
3. 卡片出来后修改标题，再从聊天框补充细节。确认 title 保留，event 更新。
4. 生成后点「返回故事卡」再点「继续聊聊」，等助手主动问新问题后说「不是南京，是苏州，写得朴素一点」。检查分析、写作、核对节点均看得到更正。新稿不含南京，旧稿仍可展开。
5. 测试「不要写具体住址」和敏感信息提醒。确认生成、核对均遵守删除要求。
6. 发布统一工作流后告知前后端同学，用虚构素材联调。请勿发送 API Key 或真实用户记录。
