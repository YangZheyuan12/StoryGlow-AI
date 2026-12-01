# End-to-end tests

Playwright tests will cover the product flow across frontend and backend:

1. create a conversation
2. submit story material
3. answer or stop follow-up questions
4. review and edit the story card
5. confirm and generate a draft
6. retry recoverable failures without losing state

Use anonymized fixtures and a fake Dify adapter in CI. Live Dify tests should run separately and
must read credentials from repository secrets.

