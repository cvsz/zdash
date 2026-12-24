from __future__ import annotations

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest

from app.api import trading
from app.auth.dependencies import get_current_user
from app.auth.models import AuthSession
from app.main import app


@pytest.fixture
def client():
    previous_overrides = app.dependency_overrides.copy()
    test_client = TestClient(app)
    try:
        yield test_client
    finally:
        test_client.close()
        app.dependency_overrides = previous_overrides


def _payload() -> dict:
    return {
        "signal": {
            "symbol": "XAUUSD",
            "timeframe": "M5",
            "direction": "buy",
            "strategy": "rbac-regression",
            "confidence": 0.9,
            "entry": 2000.0,
            "stop_loss": 1990.0,
            "take_profit": 2020.0,
            "reason": "isolated dry-run regression",
        },
        "dry_run": False,
        "confirmation": True,
    }


def test_legacy_dry_run_requires_authentication(client):
    def reject_anonymous():
        raise HTTPException(status_code=401, detail="Missing bearer token")

    app.dependency_overrides[get_current_user] = reject_anonymous

    response = client.post("/api/trading/dry-run", json=_payload())

    assert response.status_code == 401


def test_legacy_dry_run_requires_permission(client):
    app.dependency_overrides[get_current_user] = lambda: AuthSession(
        username="viewer@example.test",
        role="viewer",
    )

    response = client.post("/api/trading/dry-run", json=_payload())

    assert response.status_code == 403


def test_legacy_dry_run_preserves_safe_execution_flags(client, monkeypatch):
    app.dependency_overrides[get_current_user] = lambda: AuthSession(
        username="operator@example.test",
        role="operator",
    )
    captured = {}

    class Result:
        def model_dump(self, mode="python"):
            return {
                "ok": True,
                "status": "simulated",
                "dry_run": captured["request"].dry_run,
            }

    def fake_execute(request):
        captured["request"] = request
        return Result()

    monkeypatch.setattr(trading.service.execution_engine, "execute", fake_execute)

    response = client.post("/api/trading/dry-run", json=_payload())

    assert response.status_code == 200
    assert captured["request"].dry_run is True
    assert captured["request"].confirmation is False
