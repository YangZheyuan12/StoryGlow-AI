# End-to-end tests

The backend end-to-end test lives at `apps/api/tests/test_e2e_mock_story.py`. It runs the fixed,
anonymized `content/examples/retirement-dance.json` story through the real HTTP routes and validates
every response against the public schema. The covered flow is:

1. create a conversation
2. submit story material
3. answer or stop follow-up questions
4. review and edit the story card
5. confirm and generate a draft

CI pins `AGENT_BACKEND=mock` and `STORAGE_BACKEND=memory`, while a disposable PostgreSQL service is
used only by transaction integration tests. This makes the frontend-facing flow deterministic and
independent of Dify. Live Dify tests must run separately and read credentials from repository
secrets.
