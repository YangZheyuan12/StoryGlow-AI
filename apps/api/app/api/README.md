# API routes

Add versioned routes under `v1/`. The first contract should contain:

- `POST /api/v1/conversations`
- `GET /api/v1/conversations/{conversation_id}`
- `POST /api/v1/conversations/{conversation_id}/interactions`

The route layer validates HTTP input and delegates business decisions to `services` and `agent`.

