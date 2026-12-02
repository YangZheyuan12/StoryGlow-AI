# Core configuration

Keep environment loading, logging configuration, error types, and shared constants here.
Application secrets must come from environment variables and must never be committed.

`settings.py` loads `.env` and selects `memory` or `postgres` storage. Memory remains the safe
default; persistent mode must be enabled explicitly with `STORAGE_BACKEND=postgres`.
It also parses the comma-separated `API_CORS_ORIGINS` allowlist used by browser clients.

`AGENT_BACKEND` independently selects `mock` or `dify`. Dify mode requires PostgreSQL so every
external run has a durable tracking record, and requires an API key for each of the four workflow
tasks (or one shared fallback key).

`request_logging.py` assigns or validates `X-Request-ID` and writes privacy-safe JSON completion
logs. The allowlist is deliberately limited to correlation identifiers, method, route template,
status, elapsed time, and error type. Do not add request bodies, query strings, story fields, or
generated content to these records.
