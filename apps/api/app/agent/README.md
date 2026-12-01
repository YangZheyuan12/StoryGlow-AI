# Agent Harness

AI generation is implemented in Dify, while this package owns deterministic rules:

- validate Dify input and output
- enforce the maximum of three follow-up questions
- require story-card confirmation before drafting
- prevent duplicate requests and stale-page updates
- keep confirmed facts as the only source for the final draft
- apply timeout, retry, fallback, and logging policies

Suggested modules:

```text
contracts.py     Pydantic request and response models
dify_client.py   server-side Dify HTTP client
harness.py       one-turn execution entry point
policies.py      hard rules that prompts cannot override
state.py         conversation phases and transitions
```

