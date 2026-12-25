# Agent Harness

AI generation is implemented in Dify, while this package owns deterministic rules:

- validate Dify input and output
- analyze supported facts and missing slots before every state transition
- route follow-ups according to workflow mode and readiness
- require story-card confirmation before drafting
- prevent duplicate requests and stale-page updates
- provide the confirmed card and conversation history for drafting and verification
- apply timeout, retry, fallback, and logging policies

Suggested modules:

```text
contracts.py     Pydantic request and response models
dify_client.py   server-side Dify HTTP client
harness.py       one-turn execution entry point
policies.py      hard rules that prompts cannot override
state.py         conversation phases and transitions
```

## Current mock mode

Phase 2 uses `MockAgentGateway`, a deterministic implementation of `AgentGateway`. It asks one
opening question, detects which story slots are still missing, and asks at most three targeted
follow-up questions. A complete first answer can move directly to review. It builds a story card
from the submitted answers and writes a draft only from the confirmed card. It does not require
PostgreSQL, Dify, or network access.

## Dify mode

`DifyAgentGateway` implements the same interface with a unified router or legacy workflows. `DifyClient` uses
the blocking Workflow API, server-side bearer keys, a configured timeout, and bounded retries.
Every returned JSON envelope and task payload is validated before the conversation can advance.
`analyze_turn` receives both the answers and their question-slot labels. By default,
the four-branch workflow uses optional `data.next_action` (ask, respond, clarify,
review, safety). Safety review takes priority. Without next_action, true
`ready_to_generate` opens review. Otherwise an explicit empty missing_slots
with reply displays that reply, while remaining cases call compose_question.
Use `DIFY_WORKFLOW_MODE=three_branch` for combined analysis and questions.

Each run starts and finishes a `workflow_runs` record through the recorder interface. Input
summaries contain only field names and sizes, not the user's story text. A failed request or invalid
output becomes the retryable public `DIFY_UNAVAILABLE` error and leaves the stored conversation at
its previous version.
