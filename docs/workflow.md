# Product workflow

The backend is the source of truth for the current state. The frontend renders `ui_state` and the
returned `actions`; it must not infer a state transition from a Dify response.

| State | User-facing meaning | Allowed actions |
| --- | --- | --- |
| `question` | Tell and complete the story | `submit`, `skip`, `organize` |
| `review` | Review or edit the story card | `edit_story_card`, `confirm_story_card` |
| `draft` | Generate or review the draft | `generate_draft`, `regenerate`, `finish` |
| `complete` | The story is complete | `continue_editing`, `restart` |

## State transitions

| Current state | Trigger | Next state |
| --- | --- | --- |
| `question` | More information is needed and fewer than three follow-ups were asked | `question` |
| `question` | User skips a slot and another unskipped slot is missing | `question` |
| `question` | No information slots are missing, safety review is needed, three follow-ups were asked, or the user organizes early | `review` |
| `review` | Edit the story card | `review` with a new data version |
| `review` | Confirm the story card | `draft` |
| `draft` | Generate or regenerate from the latest confirmed card | `draft` |
| `draft` | Finish | `complete` |
| `complete` | Restart | create a new conversation in `question` |

## Hard rules

- Ask at most three follow-up questions and return only one question at a time.
- Analyze the complete labelled answer history before choosing the next state.
- A generated follow-up must target one of the slots reported missing by `analyze_turn`.
- A skipped slot is recorded separately and must not be fabricated into the story card or asked again.
- The server persists the guide/user transcript; the frontend restores it instead of rebuilding context locally.
- Never ask another question after the third follow-up or after the conversation is complete.
- Never generate a draft before the story card has been confirmed.
- Generate a draft only from the latest confirmed story-card version.
- Reject actions that are not listed for the current state.
- Every successful mutation increments `version` by one.
- Every mutation carries `expected_version`; reject a stale request with `VERSION_CONFLICT`.
- Every mutation carries `request_id`; a repeated request ID must not repeat side effects.
- Dify output can suggest content but cannot change `ui_state` directly.

The public request, response, and error structures are defined in `contracts/conversation-api.md`
and implemented as Pydantic models in `apps/api/app/schemas`.
