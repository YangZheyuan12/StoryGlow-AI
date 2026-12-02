# API schemas

Pydantic models for HTTP requests and responses live here. They are separate from SQLAlchemy
models so the public API does not expose internal database fields.

- `conversation.py` defines the four UI states, state-specific actions, story data, and mutation
  request models.
- `errors.py` defines the stable public error envelope and error codes.

All public models reject unknown fields. Contract changes must update the matching files in
`contracts/` and their schema tests in the same change.
