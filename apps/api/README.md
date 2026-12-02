# StoryGlow API

FastAPI service responsible for:

- conversation state and the three-follow-up limit
- story-card confirmation and version checks
- PostgreSQL persistence
- Dify API calls and response validation
- stable responses for the frontend

## Modules

```text
app/
├─ api/             HTTP routes
├─ agent/           Dify client, contracts, harness and hard rules
├─ core/            settings and shared configuration
├─ db/              database engine and sessions
├─ models/          SQLAlchemy database models
├─ schemas/         request and response models
└─ services/        application services
```

## Local development

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
uvicorn app.main:app --reload --port 8000
```

Open `http://localhost:8000/docs` for the generated API documentation.

## Phase 1 contract

The first backend phase is defined in:

- `../../docs/workflow.md`: states, transitions, and deterministic rules
- `../../contracts/conversation-api.md`: v1 endpoints and error mapping
- `app/schemas/`: executable Pydantic request and response models
- `../../contracts/examples/`: frontend-ready JSON examples

Validate the contract and the existing health endpoint without starting PostgreSQL or Dify:

```bash
pytest -q
ruff check .
```

## Phase 2 mock workflow

The API now runs a complete process-local workflow with `MockAgentGateway` and an in-memory
repository. PostgreSQL and Dify do not need to be running.

1. Start the service with `uvicorn app.main:app --reload --port 8000`.
2. Open `http://localhost:8000/docs`.
3. Create a conversation with `POST /api/v1/conversations`.
4. Submit the opening answer and up to three follow-up answers with `/turns`, or use `/organize`
   early.
5. Review or edit the story card, confirm it, generate a draft, and complete the story.

The fixed demo input is stored in `../../content/examples/retirement-dance.json`. The end-to-end
mock test runs the same story through the entire API.

With the API running, execute the complete demo sequence (two answers, early organization, story
card edit, confirmation, draft, and completion) in another terminal:

```bash
python scripts/demo_mock_flow.py
```

## Phase 3 formal API contract

Every modifying request has a UUID `request_id`; every modifying request after creation also has an
`expected_version`. Mutations are serialized per conversation so concurrent duplicate requests do
not repeat Agent work, and stale concurrent updates return `VERSION_CONFLICT`.

FastAPI operation IDs are stable for frontend code generation. Regenerate the committed OpenAPI
contract after any route or schema change:

```bash
python scripts/export_openapi.py
python scripts/export_openapi.py --check
```

The test suite checks that the committed contract matches the running application.

## Phase 4 PostgreSQL persistence

The service now supports two storage modes:

- `STORAGE_BACKEND=memory` keeps the fast, dependency-free development workflow.
- `STORAGE_BACKEND=postgres` stores conversations and interaction history in PostgreSQL.

To run the persistent mode from the repository root:

```powershell
Copy-Item .env.example .env
# Set STORAGE_BACKEND=postgres in .env.
docker compose up -d postgres
Set-Location apps/api
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

Each mutation updates the conversation and appends its interaction in one database transaction.
Updates use the API version as an optimistic lock, so a stale browser cannot overwrite a newer
confirmed story card. Creation and later mutations remain idempotent by `request_id` across service
restarts.

Local demo maintenance commands require PostgreSQL mode. The reset command additionally refuses to
run outside `development`, `local`, or `test`, and requires an explicit confirmation flag:

```powershell
python scripts/reset_demo_data.py --yes
python scripts/seed_demo_data.py
```

The seed command creates a review-confirmed, generated draft from
`../../content/examples/retirement-dance.json`. Run migrations before either command.

For a live persistence test, point `TEST_DATABASE_URL` at a migrated disposable database:

```powershell
$env:TEST_DATABASE_URL = $env:DATABASE_URL
pytest -q -m integration
```

## Phase 5 Dify Agent integration

The HTTP API and `ConversationService` use the same `AgentGateway` contract in both modes. Mock mode
remains the default. To enable Dify, first import and publish the four files in
`../../dify/workflows`, then configure PostgreSQL and the task API keys:

```dotenv
STORAGE_BACKEND=postgres
AGENT_BACKEND=dify
DIFY_ANALYZE_TURN_API_KEY=app-...
DIFY_COMPOSE_QUESTION_API_KEY=app-...
DIFY_WRITE_DRAFT_API_KEY=app-...
DIFY_VERIFY_DRAFT_API_KEY=app-...
DIFY_WORKFLOW_VERSION=1.0.0
```

`DIFY_API_KEY` can be used as a fallback for every task when a deployment exposes one combined
router workflow. Task-specific keys take precedence.

The backend calls Dify's blocking Workflow endpoint with a 20-second timeout by default and retries
retryable failures once. Configure this with `DIFY_TIMEOUT_SECONDS`, `DIFY_MAX_RETRIES`, and
`DIFY_RETRY_BACKOFF_SECONDS`. Every output must be raw JSON matching the versioned envelope and task
schema. Invalid JSON, missing or extra fields, task/version mismatches, timeouts, and failed runs
return `DIFY_UNAVAILABLE` without committing the pending conversation change.

Every call is tracked in PostgreSQL `workflow_runs`. Only input field names and sizes are saved in
`input_summary`; raw story content and Dify credentials are not logged.

## Phase 6 automated verification and observability

The automated suite now covers state transitions, the three-follow-up ceiling, optimistic version
locks, unified HTTP error mapping, Dify failure recovery, API schemas, and the fixed anonymized
story from conversation creation through draft generation. PostgreSQL integration tests also race
two writers against the same version and verify that the losing interaction is rolled back.

Run the local checks with mock Agent mode (the PostgreSQL tests skip when no disposable database is
configured):

```powershell
$env:AGENT_BACKEND = "mock"
$env:STORAGE_BACKEND = "memory"
python -m ruff check .
python scripts/export_openapi.py --check
python -m pytest -q
```

GitHub Actions uses the same deterministic mock Agent and starts PostgreSQL 16 for the transaction
tests, so CI never depends on Dify availability or credentials. Live Dify checks remain separate.

Every HTTP response includes `X-Request-ID`. Each completed request emits one JSON log containing
the request ID, conversation ID when present, route, status, elapsed milliseconds, and error type.
Request bodies, answers, story cards, drafts, credentials, and raw story text are never logged.
`API_CORS_ORIGINS` accepts a comma-separated frontend origin list; allowed browser clients can send
`X-Request-ID` and read it from both successful and error responses.

## Phase 7 demo and delivery

The repository-root README is the clean-machine installation runbook. After starting the API in
`memory + mock` mode, run the deterministic presentation sequence:

```powershell
python scripts/demo_mock_flow.py
```

The script checks every expected state while creating a conversation, submitting two answers,
organizing early, editing and confirming the story card, and generating a verified draft. Add
`--complete` to demonstrate the final state or `--base-url` when the API uses another port.

Validate that the secret-free environment template, OpenAPI file, example requests, four Dify
exports, migration, demo fixture, script, and presentation runbook are present:

```powershell
python scripts/verify_delivery.py
```

The recommended presentation order and fallback plan are documented in
`../../docs/demo-runbook.md`. Mock mode is the guaranteed offline fallback; changing Agent mode
does not change the HTTP contract.
