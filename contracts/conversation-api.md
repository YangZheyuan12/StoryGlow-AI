# Conversation API contract (v1)

Base path: `/api/v1`

The frontend uses one `ConversationResponse` shape in all four UI states. Nullable fields remain in
the payload so the frontend does not need a Dify-specific response type.

## Authentication

Public account and conversation endpoints require a logged-in user. Send the token from
`POST /api/v1/auth/register` or `POST /api/v1/auth/login` as `Authorization: Bearer <token>`.
The internal model proxy uses a separate short-lived run-token scheme described below.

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
| `GET /api/v1/me/models` | List my model configurations | none |
| `POST /api/v1/me/models` | Add an OpenAI-compatible model | `CreateModelConfigRequest` |
| `PATCH /api/v1/me/models/{id}` | Update a model without exposing its saved key | `UpdateModelConfigRequest` |
| `DELETE /api/v1/me/models/{id}` | Delete a model configuration | none |
| `POST /api/v1/me/models/{id}/default` | Make a model the account default | none |
| `POST /api/v1/me/models/{id}/test` | Send a minimal connection test | none |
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

Accounts with the simple `is_admin` flag bypass this allowance entirely: they do not need an
`X-Device-Id` for draft generation, do not create usage reservations, and receive
`unlimited: true` from `GET /me/quota`.

A token lives for 30 days. Conversations are visible only to their owner: another user receives
`404 CONVERSATION_NOT_FOUND`, the same as for an id that does not exist, so ownership cannot be
probed. `AUTH_REQUIRED=false` disables the check for local mock demos only.

### Personal model configurations

Model configurations belong to the logged-in account. The first saved model becomes the default;
the explicit `/default` endpoint moves that designation atomically. Responses expose only a masked
API-key hint, never the original key. The server must set `MODEL_CONFIG_ENCRYPTION_KEY` before a
model can be saved or tested. Connection tests call the configured OpenAI Chat Completions endpoint
with a minimal prompt and return reported token counts when the provider supplies them.
New conversations inherit the enabled default model. A caller may instead send
`CreateConversationRequest.model_config_id`; only an enabled model owned by that account is
accepted. Sending `null` to the conversation model endpoint clears the personal-model selection
and returns the conversation to the system/Dify model path.

## Endpoints

| Method and path | Purpose | Request model |
| --- | --- | --- |
| `POST /conversations` | Start a conversation and return the opening question | `CreateConversationRequest` |
| `GET /conversations/{conversation_id}` | Restore current progress | none |
| `PATCH /conversations/{conversation_id}/model` | Select or clear this conversation's model | `SelectConversationModelRequest` |
| `POST /conversations/{conversation_id}/turns` | Submit one answer | `SubmitTurnRequest` |
| `POST /conversations/{conversation_id}/skip` | Skip the current question without inventing an answer | `SkipQuestionRequest` |
| `POST /conversations/{conversation_id}/organize` | Stop asking and build the story card | `OrganizeConversationRequest` |
| `PATCH /conversations/{conversation_id}/story-card` | Edit the story card | `UpdateStoryCardRequest` |
| `POST /conversations/{conversation_id}/story-card/confirm` | Confirm the current story card | `ConfirmStoryCardRequest` |
| `POST /conversations/{conversation_id}/draft` | Generate or regenerate the draft | `GenerateDraftRequest` |
| `POST /conversations/{conversation_id}/complete` | Finish the current story | `CompleteConversationRequest` |
| `GET /me/models` | List the current account's model configurations | none |
| `POST /me/models` | Add an encrypted personal model configuration | `CreateModelConfigRequest` |
| `PATCH /me/models/{model_config_id}` | Update a personal model configuration | `UpdateModelConfigRequest` |
| `DELETE /me/models/{model_config_id}` | Delete a personal model configuration | none |
| `POST /me/models/{model_config_id}/default` | Make an enabled model the account default | none |
| `POST /me/models/{model_config_id}/test` | Test the saved provider connection | none |
| `GET /me/model-usage` | Read account/conversation Token totals and recent model calls | query parameters |
| `POST /internal/model-proxy/chat-completions` | Dify-only model proxy call | `ModelProxyRequest` |

All mutation requests contain a UUID `request_id`. Except for creation, they also contain the
client's integer `expected_version`.

Every response also returns an `X-Request-ID` header. The frontend should include its own safe
request ID when possible and show the returned ID in support or retry diagnostics; error payloads
carry the same value in `error.request_id`.

## Successful response

Every successful endpoint returns the same top-level object:

- `conversation_id`: stable conversation identifier.
- `model_config_id`: the selected personal model, or `null` for the system/Dify model path.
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

### Internal model proxy

The proxy endpoint is not authenticated with a user session. It requires a short-lived Bearer run
token issued by the backend when a Dify workflow starts. The signed token fixes the account,
conversation, workflow run, task, and selected model configuration; callers cannot choose these
fields in the request body. The request accepts normalized `system`, `user`, and `assistant`
messages plus optional `temperature` and `max_tokens` values.

The backend decrypts the selected API key only for the provider request. The token and API key are
never stored in `model_runs`. Each successful or failed provider call stores its normalized request,
normalized response or error, duration, provider request ID, and reported prompt/completion/total
tokens. Replaying a successful run token returns the stored response without calling the provider
again. `MODEL_PROXY_ENABLED` remains `false` until the proxy-aware Dify workflows from step 5 are
published.

`GET /me/model-usage` is authenticated and always scopes records to the current account. Supplying
`conversation_id` additionally filters recent calls and returns that story's aggregate; the account
aggregate remains account-wide. The response exposes normalized prompts, successful model output,
status, duration, safe error codes, and provider-reported Token counts, but never API keys, run
tokens, provider error bodies, or another account's records.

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
| `404` | `MODEL_CONFIG_NOT_FOUND` | The model configuration is missing or belongs to another account |
| `409` | `MODEL_CONFIG_CONFLICT` | The account already has a model with this display name |
| `503` | `MODEL_CONFIG_UNAVAILABLE` | The server model-key encryption setting is unavailable |
| `502` | `MODEL_CONNECTION_FAILED` | The configured provider rejected or could not complete the test |
| `401` | `MODEL_PROXY_TOKEN_INVALID` | The internal model run token is missing, invalid, or expired |
| `409` | `MODEL_PROXY_DUPLICATE` | The model run is already in progress or previously failed |
| `502` | `MODEL_PROVIDER_ERROR` | The configured provider rejected or could not complete the call |
| `502` | `MODEL_PROVIDER_RESPONSE_INVALID` | The provider response or JSON content is invalid |
| `429` | `TOO_MANY_ATTEMPTS` | Five failed logins; retry after 15 minutes |
| `500` | `INTERNAL_ERROR` | Unexpected server failure |

Only `DIFY_UNAVAILABLE` and `TOO_MANY_ATTEMPTS` are retryable by default. A Dify failure must preserve the current state and
accepted user input so the user can continue or retry.

## Contract examples

The JSON files under `contracts/examples` cover requests, all four UI states, and a representative
error. Tests parse these files with the public Pydantic models to prevent drift.
