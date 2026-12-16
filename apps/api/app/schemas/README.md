# API schemas

Pydantic models for HTTP requests and responses live here. They are separate from SQLAlchemy
models so the public API does not expose internal database fields.

- `conversation.py` defines the four UI states, state-specific actions, story data, and mutation
  request models.
- `errors.py` defines the stable public error envelope and error codes.
- `model_config.py` defines personal model CRUD and connection-test contracts without exposing API keys.
- `model_proxy.py` defines the normalized internal Chat Completions proxy contract.
- `model_usage.py` defines account/conversation Token totals and user-scoped model call records.

All public models reject unknown fields. Contract changes must update the matching files in
`contracts/` and their schema tests in the same change.
