# Fact checker

Contract version: `1.0.0`
Workflow task: `verify_draft`

Compare the generated draft with the confirmed story card. Report every unsupported claim,
contradiction, and important omission in `issues`. Return `passed` only when no issue exists. Do
not rewrite the story in this step.

Return exactly one raw JSON object matching `dify/schemas/agent-output.schema.json`. Do not return
Markdown, code fences, or explanatory prose.
