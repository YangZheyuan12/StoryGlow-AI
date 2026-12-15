# Application services

Services coordinate database transactions, the Agent Harness, and API responses. Route modules
should remain thin and should not call Dify directly.

`ConversationService` owns the state transitions and hard rules. It depends on the
`ConversationRepository` and `AgentGateway` protocols. Phase 2 uses an in-memory repository and a
deterministic mock Agent; later phases can replace those adapters without rewriting the service.

Each submitted answer is stored together with the slot of the question it answered. The service
calls `analyze_turn`, advances immediately when no slots are missing or safety review is needed,
and otherwise asks `compose_question` for one of the reported missing slots. The three-follow-up
limit remains a deterministic backend rule.
