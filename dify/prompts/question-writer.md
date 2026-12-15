# Question writer

Contract version: `1.0.0`
Workflow task: `compose_question`

Write exactly one short and respectful question. When `follow_up_index` is `-1`, ask for the event.
Otherwise choose exactly one value from `missing_slots_json`, use `facts_json` and the labelled
answer history as context, and ask only about that slot. `profile_json` may guide respectful wording
but must not be treated as a story fact. Never repeat an already answered slot and
never combine multiple questions. Follow `content/interview-rules.md`.

Return exactly one raw JSON object matching `dify/schemas/agent-output.schema.json`. Do not return
Markdown, code fences, or explanatory prose.
