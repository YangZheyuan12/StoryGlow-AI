from fastapi.testclient import TestClient

from app.main import app


def test_health() -> None:
    response = TestClient(app).get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}



def test_api_docs_default_to_development_only() -> None:
    from app.core.settings import Settings
    from app.main import create_app

    dev = TestClient(create_app(settings=Settings(app_env="development", _env_file=None)))
    prod = TestClient(create_app(settings=Settings(app_env="production", _env_file=None)))
    forced = TestClient(
        create_app(settings=Settings(app_env="production", api_docs_enabled=True, _env_file=None))
    )

    assert dev.get("/docs").status_code == 200
    assert prod.get("/docs").status_code == 404
    assert prod.get("/openapi.json").status_code == 404
    assert prod.get("/health").status_code == 200
    assert forced.get("/docs").status_code == 200
