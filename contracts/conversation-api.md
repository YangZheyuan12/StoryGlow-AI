# Conversation API contract (v1)

Base path: `/api/v1`

The frontend uses one `ConversationResponse` shape in all four UI states. Nullable fields remain in
the payload so the frontend does not need a Dify-specific response type.

## Authentication

Every endpoint in this file requires a logged-in user. Send the token from
`POST /api/v1/auth/register` or `POST /api/v1/auth/login` as `Authorization: Bearer <token>`.

| Method and path | Purpose | Request model |
| --- | --- | --- |
| `POST /api/v1/auth/register` | Create an account and return a token | `RegisterRequest` |
| `POST /api/v1/auth/login` | Log in and return a token | `LoginRequest` |
| `POST /api/v1/auth/logout` | Revoke the current token | none |
| `GET /api/v1/me` | Read the current account | none |
| `PATCH /api/v1/me` | Change nickname or profile | `UpdateMeRequest` |
| `GET /api/v1/me/conversations` | List my stories for the library view | none |
| `GET /api/v1/me/quota` | Remaining free draft generations | none |
| `GET /api/v1/me/export` | Download all my data as JSON | none |
| `POST /api/v1/me/delete` | Delete the account and every conversation | `DeleteAccountRequest` |
| `GET /api/v1/community/stories` | Paginated public stories | query `limit`, `offset` |
| `POST /api/v1/conversations/{id}/publish` | Publish a passed draft to the community | none |
| `DELETE /api/v1/conversations/{id}/publish` | Withdraw my published story | none |

### Free generation allowance

`POST /conversations/{id}/draft` requires an `X-Device-Id` header (16-64 characters of
`A-Za-z0-9_-`, generated once per browser). The first draft of each conversation consumes one of
`FREE_GENERATIONS_PER_DEVICE` (default 1); regenerating the same conversation is free. The count is
shared by device and account, so a new account on a used device, or a used account on a new
device, is refused with `403 QUOTA_EXCEEDED`. A failed generation releases its reservation, and
usage survives account deletion. `0` turns the limit off.

A token lives for 30 days. Conversations are visible only to their owner: another user receives
`404 CONVERSATION_NOT_FOUND`, the same as for an id that does not exist, so ownership cannot be
probed. `AUTH_REQUIRED=false` disables the check for local mock demos only.

## Endpoints

| Method and path | Purpose | Request model |
| --- | --- | --- |
| `POST /conversations` | Start a conversation and return the opening question | `CreateConversationRequest` |
| `GET /conversations/{conversation_id}` | Restore current progress | none |
| `POST /conversations/{conversation_id}/turns` | Submit one answer | `SubmitTurnRequest` |
| `POST /conversations/{conversation_id}/skip` | Skip the current question without inventing an answer | `SkipQuestionRequest` |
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
- `messages`: server-owned guide/user transcript used to restore the conversation after refresh.
- `actions`: the only operations the frontend should currently enable.

`CreateConversationRequest.profile` optionally carries `ageRange`, `gender`, and `hobbies`. The
profile can guide respectful wording but is not evidence for any story fact.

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
| `401` | `UNAUTHORIZED` | Missing or expired token |
| `401` | `INVALID_CREDENTIALS` | Wrong username or password |
| `403` | `INVALID_INVITE_CODE` | Registration needs the internal invite code |
| `403` | `QUOTA_EXCEEDED` | Free draft generations for this device or account are used up |
| `409` | `USERNAME_TAKEN` | The username is already registered |
| `429` | `TOO_MANY_ATTEMPTS` | Five failed logins; retry after 15 minutes |
| `500` | `INTERNAL_ERROR` | Unexpected server failure |

Only `DIFY_UNAVAILABLE` and `TOO_MANY_ATTEMPTS` are retryable by default. A Dify failure must preserve the current state and
accepted user input so the user can continue or retry.

## Contract examples

The JSON files under `contracts/examples` cover requests, all four UI states, and a representative
error. Tests parse these files with the public Pydantic models to prevent drift.
