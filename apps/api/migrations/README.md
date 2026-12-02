# Database migrations

Every database schema change must include a migration and a downgrade path. Run migrations from
`apps/api` after configuring `DATABASE_URL`:

```powershell
alembic upgrade head
```

The first revision creates `conversations`, `interactions`, and `workflow_runs`, including indexes
for conversation lookup, creation time, and interaction order. Generate future revisions with:

```powershell
alembic revision --autogenerate -m "describe the change"
```
