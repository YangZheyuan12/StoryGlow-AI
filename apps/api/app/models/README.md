# SQLAlchemy models

Database models live here. Flexible story fields such as `confirmed_facts`, `story_card`, and
`asked_slots` should use PostgreSQL `JSONB`; IDs, phases, counters, versions, and timestamps
should use normal typed columns.

