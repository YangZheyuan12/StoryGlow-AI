# Database

PostgreSQL is the source of truth for conversation state. Use SQLAlchemy async sessions and
Alembic migrations. Do not rely on Dify conversation memory as the product state.

Initial tables:

- `conversations`
- `interactions`
- `workflow_runs`

