# API routes

Add versioned routes under `v1/`. The first contract should contain:

- `POST /api/v1/conversations`
- `GET /api/v1/conversations/{conversation_id}`
- `POST /api/v1/conversations/{conversation_id}/turns`
- `POST /api/v1/conversations/{conversation_id}/organize`
- `PATCH /api/v1/conversations/{conversation_id}/story-card`
- `POST /api/v1/conversations/{conversation_id}/story-card/confirm`
- `POST /api/v1/conversations/{conversation_id}/draft`
- `POST /api/v1/conversations/{conversation_id}/complete`

The route layer validates HTTP input and delegates business decisions to `services` and `agent`.
