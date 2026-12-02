# Dify assets

This directory is the version-controlled copy of the Dify implementation.

- `workflows`: exported Dify DSL/YAML files
- `prompts`: prompt source files reviewed by Agent and content teammates
- `schemas`: expected structured outputs validated by the backend Harness

Every published Dify change should include an updated export and its related prompt or schema
change in the same pull request.

The current Agent contract version is `1.0.0`. Workflow filenames, embedded workflow prompts,
source prompts, the JSON Schema, and `DIFY_WORKFLOW_VERSION` must be updated together whenever the
structured output changes.

For a new Dify workspace, import and publish the four YAML files from `workflows`, then copy each
application API key into the matching `DIFY_*_API_KEY` variable in the local `.env`. Never write
keys into an exported workflow or commit them. The backend must use `STORAGE_BACKEND=postgres` and
`AGENT_BACKEND=dify`; switch only `AGENT_BACKEND` back to `mock` for an offline demo.
