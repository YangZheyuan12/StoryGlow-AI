# Architecture

```text
Next.js web
    ↓ HTTPS/JSON
FastAPI API + Agent Harness
    ├─ PostgreSQL: product state and confirmed facts
    └─ Dify Workflow API: extraction, question writing, drafting, verification
```

## Source of truth

PostgreSQL is the source of truth. Dify performs one requested AI task and returns structured
output; it does not decide irreversible product state transitions.

## Boundaries

- Frontend renders API states and does not call Dify directly.
- Backend enforces hard rules and validates every Dify response.
- Dify owns model prompts and AI task orchestration.
- Content files define human-reviewed interviewing, writing, and safety rules.

