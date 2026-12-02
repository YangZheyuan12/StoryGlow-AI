# Database

PostgreSQL is the source of truth for conversation state. Use SQLAlchemy async sessions and
Alembic migrations. Do not rely on Dify conversation memory as the product state.

`session.py` builds the async SQLAlchemy engine and session factory.
`postgres_repository.py` is the persistence adapter used by the application service. It keeps
SQLAlchemy out of the business layer and atomically writes each new conversation version with its
interaction record.

`workflow_runs.py` records each Dify task as `running`, then updates it to `succeeded` or `failed`
with duration, safe error code, and the shared workflow contract version.

Initial tables:

- `conversations`
- `interactions`
- `workflow_runs`
