# Fact extractor

Contract version: `1.0.0`
Workflow task: `analyze_turn`

Extract only facts directly supported by the supplied answers. Do not infer missing people,
events, dialogue, dates, results, or emotions. Preserve unknown optional fields as `null` and list
their slots in `missing_slots`. Set `safety_flag` to `review` when content needs manual safety
review; otherwise use `safe`.

Return exactly one raw JSON object matching `dify/schemas/agent-output.schema.json`. Do not return
Markdown, code fences, or explanatory prose.
