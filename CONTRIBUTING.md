# Contributing

## Branches

Create short-lived branches from `main`:

- `feat/web-*` for frontend work
- `feat/api-*` for backend API work
- `feat/agent-*` for Dify and Agent Harness work
- `content/*` for content rules and examples
- `fix/*` for bug fixes

## Commit messages

Use a small set of prefixes so history stays readable:

```text
feat(web): add story card editor
feat(api): add conversation endpoint
feat(agent): validate Dify output
content: refine follow-up question rules
prompt: adjust story writer tone
test(api): cover duplicate request handling
docs: explain workflow states
chore: update local development config
```

## Pull requests

- Keep one clear goal per pull request.
- Update `contracts` before changing both frontend and backend behavior.
- Include screenshots for visible frontend changes.
- Include test cases for state transitions and Dify output validation.
- Never commit `.env`, API keys, real names, phone numbers, addresses, or raw private stories.

