# 拾光故事 AI 内容标准库

工作流依据为 StoryGlow V3.5.6 DeepSeek 导出包。内容研究与历史测算见《拾光故事pre》P25–46。历史联调记录保留原版本，示例使用合成材料。

## 阅读导航

- [三次迭代的内部对照](evaluation/iteration-results.md)
- [内容质量回归测试清单](evaluation/regression-cases.md)
- [内部评稿、重写与两稿择优](evaluation/rewrite-selection.md)
- [成稿五维评分标准](evaluation/scoring.md)
- [人工评测方法](evaluation/testing-methodology.md)
- [选样与写作取舍](rules/content-standards.md)
- [成稿事实核查规则](rules/factual-verification.md)
- [对话与追问规则](rules/follow-up.md)
- [安全信号与停问](rules/safety.md)
- [样本如何进入内容标准库](rules/sample-library.md)
- [Dify 任务流程与字段约束](rules/workflow.md)
- [故事成稿规则](rules/writing.md)

## 五个对话演示用例

按 2026-12-26《对话 AI 测试用例（演示用）》整理，判定按 V3.5.6 校对。每例只固定开场，后续根据实际追问选取素材。参见[操作方法与记录表](evaluation/testing-methodology.md#演示操作)。

- [TC-01　第一次独自坐高铁](examples/tc-01-high-speed-rail.md)
- [TC-02　只给几个字](examples/tc-02-short-input.md)
- [TC-03　拒答一个细节与停止全部追问](examples/tc-03-refusal.md)
- [TC-04　更正退休年份](examples/tc-04-correction.md)
- [TC-05　从广场舞转到孙子升学](examples/tc-05-topic-switch.md)

## 联调案例与核查练习

- [照相馆与旧相机](evaluation/photo-studio.md)
- [同学聚会的更正、删除和信息来源](evaluation/class-reunion.md)
- [苏州旅行的补写边界](evaluation/suzhou-trip.md)

## 协作约定

决策规则采用 Markdown。匿名示例放入 `examples/`，结构化测试追加到 `evaluation/cases.yaml`。涉及 `dify/prompts` 的改动由内容和 Agent 同学共同审核。

公开材料不提交真实姓名、电话、地址、工作单位、未获授权或未匿名化的私人故事。禁止提交密钥和环境文件。
