"""Routes that issue keys or change shared state must not be open to the public."""

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient

from app.auth.dependencies import get_current_user
from app.auth.models import AuthSession
from app.core.config import get_settings
from app.main import app

ADMIN_ONLY = [
    ("GET", "/api/developer/api-keys"),
    ("POST", "/api/developer/api-keys"),
    ("POST", "/api/sovereign/regions"),
    ("POST", "/api/sovereign/residency/rules"),
    ("POST", "/api/sovereign/profiles"),
    ("POST", "/api/sovereign/profiles/p1/activate"),
    ("POST", "/api/sovereign/profiles/p1/disable"),
    ("POST", "/api/sovereign/kms/register-key-ref"),
    ("POST", "/api/sovereign/kms/test"),
    ("POST", "/api/sovereign/policy-bundles"),
    ("POST", "/api/launch/release-notes/generate"),
    ("POST", "/api/launch/docs/publish"),
    ("POST", "/api/realtime/mock-event"),
]
OPERATOR = [
    ("POST", "/api/digital-twin/entities"),
    ("PATCH", "/api/digital-twin/entities/e1"),
    ("POST", "/api/digital-twin/relationships"),
    ("DELETE", "/api/digital-twin/relationships/r1"),
    ("POST", "/api/digital-twin/snapshots"),
    ("POST", "/api/digital-twin/reports"),
]
SIGNED_IN = [
    ("GET", "/api/realtime/events"),
    ("GET", "/api/sovereign/regions"),
    ("POST", "/api/sovereign/residency/evaluate"),
    ("GET", "/api/digital-twin/entities"),
    ("POST", "/api/ops/evaluate"),
    ("POST", "/api/predictive-sre/anomalies/forecast"),
]


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    monkeypatch.setenv("AUTH_ENABLED", "true")
    monkeypatch.setenv("JWT_SECRET_KEY", "isolated-test-key-with-no-production-use")
    get_settings.cache_clear()
    yield TestClient(app)
    app.dependency_overrides.pop(get_current_user, None)
    get_settings.cache_clear()


def sign_in(role: str) -> None:
    app.dependency_overrides[get_current_user] = lambda: AuthSession(
        username=f"{role}@example.invalid", role=role
    )


@pytest.mark.parametrize(("method", "path"), ADMIN_ONLY + OPERATOR + SIGNED_IN)
def test_anonymous_is_rejected(client: TestClient, method: str, path: str) -> None:
    assert client.request(method, path, json={}).status_code == 401


@pytest.mark.parametrize(("method", "path"), ADMIN_ONLY + OPERATOR)
def test_viewer_is_rejected(client: TestClient, method: str, path: str) -> None:
    sign_in("viewer")
    assert client.request(method, path, json={}).status_code == 403


@pytest.mark.parametrize(("method", "path"), ADMIN_ONLY)
def test_operator_cannot_use_admin_routes(
    client: TestClient, method: str, path: str
) -> None:
    sign_in("operator")
    assert client.request(method, path, json={}).status_code == 403


def test_allowed_roles_still_work(client: TestClient) -> None:
    sign_in("admin")
    created = client.post("/api/developer/api-keys", json={"name": "t", "scopes": []})
    assert created.status_code == 200
    key = client.get("/api/developer/api-keys").json()["data"][-1]
    assert key["created_by"] == "admin@example.invalid"
    sign_in("operator")
    assert client.post("/api/digital-twin/snapshots").status_code not in {401, 403}
    sign_in("viewer")
    assert client.get("/api/sovereign/regions").status_code == 200
