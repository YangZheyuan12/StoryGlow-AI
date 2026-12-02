# Application services

Services coordinate database transactions, the Agent Harness, and API responses. Route modules
should remain thin and should not call Dify directly.

`ConversationService` owns the state transitions and hard rules. It depends on the
`ConversationRepository` and `AgentGateway` protocols. Phase 2 uses an in-memory repository and a
deterministic mock Agent; later phases can replace those adapters without rewriting the service.
