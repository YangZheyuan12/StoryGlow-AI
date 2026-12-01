# Repository structure and ownership

| Path | Primary owner | Purpose |
| --- | --- | --- |
| `apps/web` | Frontend | Next.js application |
| `apps/api` | Agent/backend | FastAPI, PostgreSQL, and Harness |
| `dify` | Agent + content | Workflow exports, prompts, schemas |
| `content` | Content | Rules, examples, evaluation cases |
| `contracts` | Frontend + backend | Shared API contract and mocks |
| `docs` | Team | Architecture and decisions |
| `tests/e2e` | Frontend + backend | Full product flow tests |

Avoid broad pull requests that mix unrelated paths. A contract change is the main exception: update
`contracts` first, then include clearly separated frontend and backend commits.

