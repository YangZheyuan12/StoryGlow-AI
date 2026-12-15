FROM python:3.12-slim

ARG PIP_INDEX_URL=https://pypi.org/simple

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_INDEX_URL=${PIP_INDEX_URL}

WORKDIR /srv/storyglow/apps/api

COPY apps/api/pyproject.toml ./pyproject.toml
COPY apps/api/app ./app
RUN pip install --upgrade pip && pip install .

COPY apps/api/alembic.ini ./alembic.ini
COPY apps/api/migrations ./migrations

RUN addgroup --system storyglow \
    && adduser --system --ingroup storyglow --home /srv/storyglow storyglow \
    && chown -R storyglow:storyglow /srv/storyglow

USER storyglow

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
