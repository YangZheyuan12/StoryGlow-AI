# Workflow exports

The four independently testable Workflow app exports are:

- `analyze-turn-v1.0.0.yml`
- `compose-question-v1.0.0.yml`
- `write-draft-v1.0.0.yml`
- `verify-draft-v1.0.0.yml`

Import each file into Dify, select an installed model provider if the placeholder OpenAI model is
not available, publish the workflow, and create an app API key. Put the four keys in the matching
`DIFY_*_API_KEY` environment variables. A shared `DIFY_API_KEY` remains available for deployments
that combine all tasks behind one router workflow.

Each workflow accepts `schema_version` and returns a JSON string in the `result` output. The backend
rejects prose, code fences, wrong task names, wrong versions, missing fields, and extra fields.
Never place app API keys or model-provider credentials in exported files.
