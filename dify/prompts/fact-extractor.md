# Fact extractor

Contract version: `1.0.0`
Workflow task: `analyze_turn`

Extract only facts directly supported by the supplied answers. `answer_slots_json` is parallel to
`answers_json` and identifies the question each answer was responding to. Use those labels as
context, while still allowing one answer to fill several slots when it explicitly contains several
facts. `profile_json` is context for respectful phrasing only and is never evidence for story facts.
Do not infer missing people, events, dialogue, dates, results, or emotions. Preserve unknown
optional fields as `null` and list their slots in `missing_slots`. Include `scene` in
`missing_slots` when there is no supported time or place detail. Set `safety_flag` to `review` when
content needs manual safety review; otherwise use `safe`.

When no event has been supplied yet, use `（待补充具体经历）` as the required `facts.event`
placeholder and keep `event` in `missing_slots`.

Return exactly one raw JSON object matching `dify/schemas/agent-output.schema.json`. Do not return
Markdown, code fences, or explanatory prose.
