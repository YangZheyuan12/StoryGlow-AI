# Application services

Services coordinate database transactions, the Agent Harness, and API responses. Route modules
should remain thin and should not call Dify directly.

`ConversationService` owns the state transitions and hard rules. It depends on the
`ConversationRepository` and `AgentGateway` protocols. Phase 2 uses an in-memory repository and a
deterministic mock Agent; later phases can replace those adapters without rewriting the service.

Each answer is stored with its question slot. In four-branch mode, analysis determines
readiness and safety review. When more detail is needed, the service calls
`compose_question` with the conversation history. Resuming from a story card calls
the question task directly and preserves edits. In three-branch mode, analysis can
supply the question itself. Dify conversations have no fixed three-question limit.
