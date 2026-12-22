# Application services

Services coordinate database transactions, the Agent Harness, and API responses. Route modules
should remain thin and should not call Dify directly.

`ConversationService` owns the state transitions and hard rules. It depends on the
`ConversationRepository` and `AgentGateway` protocols. Phase 2 uses an in-memory repository and a
deterministic mock Agent; later phases can replace those adapters without rewriting the service.

Each answer is stored with its question slot. Analysis determines readiness, safety review,
and normally supplies the next question in `reply`, so a regular turn needs one model call.
`compose_question` remains a compatibility fallback when an older analysis omits `reply`.
Prompts carry at most the latest two assistant/user rounds; once a story card exists, it is
the cumulative fact snapshot and only the latest two labelled answers are resent. Dify
conversations have no fixed three-question limit.
