# StoryGlow API

FastAPI service responsible for:

- conversation state and the three-question limit
- story-card confirmation and version checks
- PostgreSQL persistence
- Dify API calls and response validation
- stable responses for the frontend

## Planned modules

```text
app/
├─ api/             HTTP routes
├─ agent/           Dify client, contracts, harness and hard rules
├─ core/            settings and shared configuration
├─ db/              database engine and sessions
├─ models/          SQLAlchemy database models
├─ schemas/         request and response models
└─ services/        application services
```

## Local development

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
uvicorn app.main:app --reload --port 8000
```

Open `http://localhost:8000/docs` for the generated API documentation.

