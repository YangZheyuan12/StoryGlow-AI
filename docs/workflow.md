# Product workflow

| Phase | User-facing meaning | Allowed actions |
| --- | --- | --- |
| `COLLECT` | Tell and complete the story | submit, organize |
| `REVIEW` | Review the story card | edit_card, add_more, confirm_card |
| `DRAFT` | Review the generated draft | regenerate, finish |
| `END` | Completed | restart |

Hard rules belong in the backend Harness:

- stop after three follow-up questions
- never draft before story-card confirmation
- never repeat an already asked information slot
- draft from the latest confirmed facts
- reject stale versions and duplicate request IDs

