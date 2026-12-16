# API routes

Add versioned routes under `v1/`. The first contract should contain:

- `POST /api/v1/conversations`
- `GET /api/v1/conversations/{conversation_id}`
- `PATCH /api/v1/conversations/{conversation_id}/model`
- `POST /api/v1/conversations/{conversation_id}/turns`
- `POST /api/v1/conversations/{conversation_id}/organize`
- `PATCH /api/v1/conversations/{conversation_id}/story-card`
- `POST /api/v1/conversations/{conversation_id}/story-card/confirm`
- `POST /api/v1/conversations/{conversation_id}/draft`
- `POST /api/v1/conversations/{conversation_id}/complete`
- `GET|POST /api/v1/me/models`
- `PATCH|DELETE /api/v1/me/models/{model_config_id}`
- `POST /api/v1/me/models/{model_config_id}/default`
- `POST /api/v1/me/models/{model_config_id}/test`
- `GET /api/v1/me/model-usage`
- `POST /api/v1/internal/model-proxy/chat-completions`

The route layer validates HTTP input and delegates business decisions to `services` and `agent`.
