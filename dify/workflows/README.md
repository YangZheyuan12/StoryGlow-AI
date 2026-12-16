# Workflow exports

The four independently testable Workflow app exports are:

- `analyze-turn-v1.0.0.yml`
- `compose-question-v1.0.0.yml`
- `write-draft-v1.0.0.yml`
- `verify-draft-v1.0.0.yml`

Import each file into Dify. Every export now contains two mutually exclusive model paths:

- When StoryGlow supplies `model_proxy_token`, the workflow builds the prompt, calls the backend
  model proxy over HTTP, and extracts the original Agent JSON string.
- When no token is supplied, the existing Dify LLM node remains as a compatibility fallback. Select
  an installed provider for that fallback if the placeholder OpenAI model is unavailable.

After import, change the `model_proxy_url` workflow environment variable to the public HTTPS URL
that Dify can reach. It must end with
`/api/v1/internal/model-proxy/chat-completions`. Do not use `127.0.0.1` unless Dify and the API run
in the same network namespace.

Publish each workflow, create an app API key, and put the four keys in the matching
`DIFY_*_API_KEY` environment variables. A shared `DIFY_API_KEY` remains available for deployments
that combine all tasks behind one router workflow, but these four exports are intended for the
four-key mode. Leave `DIFY_API_KEY` empty when using them. Do not enable the model proxy for a
shared router until that router has been upgraded with the same token-routing behavior.

The existing task inputs and `result` output are unchanged. `model_proxy_token` is one new optional
internal input; the backend injects a signed, short-lived token only for conversations that selected
a user model. The backend still rejects prose, code fences, wrong task names, wrong versions,
missing fields, and extra fields. Never place app API keys or model-provider credentials in
exported files.

Once all four published workflows use these exports, set `MODEL_PROXY_ENABLED=true` and configure a
strong `MODEL_PROXY_SIGNING_KEY` in the API environment. Keep the feature flag off until then so an
older published workflow never receives an unknown input.
