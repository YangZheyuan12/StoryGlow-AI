# Conversation API contract (v1)

Base path: `/api/v1`

The frontend uses one `ConversationResponse` shape in all four UI states. Nullable fields remain in
the payload so the frontend does not need a Dify-specific response type.

## Endpoints

| Method and path | Purpose | Request model |
| --- | --- | --- |
| `POST /conversations` | Start a conversation and return the opening question | `CreateConversationRequest` |
| `GET /conversations/{conversation_id}` | Restore current progress | none |
| `POST /conversations/{conversation_id}/turns` | Submit one answer | `SubmitTurnRequest` |
| `POST /conversations/{conversation_id}/organize` | Stop asking and build the story card | `OrganizeConversationRequest` |
| `PATCH /conversations/{conversation_id}/story-card` | Edit the story card | `UpdateStoryCardRequest` |
| `POST /conversations/{conversation_id}/story-card/confirm` | Confirm the current story card | `ConfirmStoryCardRequest` |
| `POST /conversations/{conversation_id}/draft` | Generate or regenerate the draft | `GenerateDraftRequest` |
| `POST /conversations/{conversation_id}/complete` | Finish the current story | `CompleteConversationRequest` |

All mutation requests contain a UUID `request_id`. Except for creation, they also contain the
client's integer `expected_version`.

Every response also returns an `X-Request-ID` header. The frontend should include its own safe
request ID when possible and show the returned ID in support or retry diagnostics; error payloads
carry the same value in `error.request_id`.

## Successful response

Every successful endpoint returns the same top-level object:

- `conversation_id`: stable conversation identifier.
- `version`: current data version, starting at 1.
- `ui_state`: one of `question`, `review`, `draft`, or `complete`.
- `message`: user-facing status or guidance.
- `question`: one question in `question`, otherwise `null`.
- `story_card`: structured confirmed or editable facts; required from `review` onward.
- `draft`: generated and checked text; required in `complete` and otherwise nullable.
- `actions`: the only operations the frontend should currently enable.

The complete machine-readable definition lives in `apps/api/app/schemas/conversation.py`.

## Error response

Errors use one envelope:

```json
{
  "error": {
    "code": "VERSION_CONFLICT",
    "message": "页面内容已更新，请刷新后重试。",
    "retryable": false,
    "request_id": "req-server-123",
    "details": {"expected_version": 2, "current_version": 3}
  }
}
```

| HTTP status | Code | Meaning |
| --- | --- | --- |
| `422` | `INPUT_MISSING` | Required user input is absent or blank |
| `404` | `CONVERSATION_NOT_FOUND` | The requested conversation does not exist |
| `409` | `ACTION_NOT_ALLOWED` | The requested operation is invalid in the current state |
| `409` | `VERSION_CONFLICT` | `expected_version` is not current |
| `503` | `DIFY_UNAVAILABLE` | Dify timed out or is temporarily unavailable |
| `500` | `INTERNAL_ERROR` | Unexpected server failure |

Only `DIFY_UNAVAILABLE` is retryable by default. A Dify failure must preserve the current state and
accepted user input so the user can continue or retry.

## Contract examples

The JSON files under `contracts/examples` cover requests, all four UI states, and a representative
error. Tests parse these files with the public Pydantic models to prevent drift.
