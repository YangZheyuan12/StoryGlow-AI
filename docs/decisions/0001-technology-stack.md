# 0001 — Initial technology stack

Status: Accepted

## Decision

- Next.js and TypeScript for the web application
- FastAPI and Python 3.12+ for the backend
- PostgreSQL for product state
- SQLAlchemy and Alembic for persistence and migrations
- Dify Workflow for AI tasks
- A lightweight backend Agent Harness for deterministic constraints
- Docker Compose for local PostgreSQL
- pytest, Vitest, Testing Library, and Playwright for testing

## Rationale

The frontend and backend can progress independently through a stable HTTP contract. Dify keeps AI
orchestration visible to Agent and content teammates, while the backend protects state transitions,
confirmed facts, retries, and security-sensitive credentials.

## Deferred

Redis, a vector database, message queues, microservices, and an additional Agent framework are not
needed for the first version.

