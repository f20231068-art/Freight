from fastapi.testclient import TestClient

from app.api.main import create_app
from app.settings import Settings


def test_health(db_url):
    app = create_app(Settings(_env_file=None, database_url=db_url))
    response = TestClient(app).get("/api/health")
    app.state.engine.dispose()
    assert response.json() == {"status": "ok", "external_calls": "replay"}


def test_secrets_are_not_shown_in_settings_repr():
    settings = Settings(_env_file=None, sarvam_api_key="sk-very-secret")
    assert "sk-very-secret" not in repr(settings)
