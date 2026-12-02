# API contracts

This directory is the handshake between frontend and backend.

- `conversation-api.md` defines the v1 endpoints, state-independent response shape, and errors.
- `openapi.json` is generated from FastAPI and is the machine-readable frontend contract.
- `examples` contains stable mock responses for frontend development.
- Generated frontend types should be committed only when the OpenAPI contract changes.

Contract changes should be reviewed by both frontend and backend owners before implementation.
Do not edit `openapi.json` by hand. From `apps/api`, regenerate and verify it with:

```bash
python scripts/export_openapi.py
python scripts/export_openapi.py --check
```
