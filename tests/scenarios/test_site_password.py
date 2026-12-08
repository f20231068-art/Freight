"""When hosted, a site password guards every page and call, but not the health check."""

import base64

from fastapi.testclient import TestClient

from app.api.main import create_app
from app.settings import Settings


def _client(tmp_path, password=None) -> TestClient:
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{(tmp_path / 'app.db').as_posix()}",
        storage_dir=tmp_path / "storage",
        call_cache_dir=tmp_path / "cache",
        site_password=password,
    )
    return TestClient(create_app(settings, start_worker=False))


def _basic(user: str, password: str) -> dict:
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    return {"Authorization": f"Basic {token}"}


def test_no_password_set_leaves_the_app_open(tmp_path):
    assert _client(tmp_path).get("/api/state").status_code == 200


def test_the_password_is_needed_for_everything_but_health(tmp_path):
    client = _client(tmp_path, "open sesame")
    refused = client.get("/api/state")
    assert refused.status_code == 401
    assert refused.headers["www-authenticate"].startswith("Basic")
    assert client.get("/api/state", headers=_basic("anyone", "wrong")).status_code == 401
    assert client.get("/api/state", headers={"Authorization": "Basic !!!"}).status_code == 401
    assert client.get("/api/state", headers=_basic("anyone", "open sesame")).status_code == 200
    assert client.get("/api/health").status_code == 200
