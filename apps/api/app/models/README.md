# SQLAlchemy models

Database models live here. Flexible story fields such as `confirmed_facts`, `story_card`, and
`asked_slots` should use PostgreSQL `JSONB`; IDs, phases, counters, versions, and timestamps
should use normal typed columns.

The initial schema stores current workflow state and idempotency data in `conversations`, the
ordered operation history in `interactions`, and Dify execution metadata in `workflow_runs`.
