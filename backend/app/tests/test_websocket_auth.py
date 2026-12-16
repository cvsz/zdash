"""Realtime and collaboration sockets follow the HTTP sign-in rules."""

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from starlette.websockets import WebSocketDisconnect

from app.api import realtime
from app.auth import websocket as ws_auth
from app.auth.jwt import create_access_token, create_refresh_token
from app.core.config import get_settings
from app.db.base import Base
from app.db.repositories import UserRepository
from app.main import app

EMAIL = "ws-test@example.invalid"
REALTIME = ["/api/realtime/ws", "/api/realtime/ws/events", "/api/realtime/ws/risk"]
PING = {"type": "system.ping"}


@pytest.fixture
def sessions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[sessionmaker, None, None]:
    monkeypatch.setenv("AUTH_ENABLED", "true")
    monkeypatch.setenv("JWT_SECRET_KEY", "isolated-test-key-with-no-production-use")
    get_settings.cache_clear()
    # The plan check is separate from sign-in and would close the socket first.
    monkeypatch.setattr(realtime.settings, "billing_enabled", False)
    engine = create_engine(
        f"sqlite:///{tmp_path / 'ws.db'}", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(ws_auth, "SessionLocal", factory)
    with factory() as db:
        UserRepository(db).create(
            email=EMAIL, password_hash="synthetic-test-hash", role="viewer"
        )
        db.commit()
    yield factory
    engine.dispose()
    get_settings.cache_clear()


def assert_rejected(path: str, protocols: list[str] | None) -> None:
    with TestClient(app).websocket_connect(path, subprotocols=protocols) as ws:
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
    assert closed.value.code == 1008


@pytest.mark.parametrize("path", REALTIME)
def test_realtime_rejects_missing_and_wrong_tokens(
    sessions: sessionmaker, path: str
) -> None:
    assert_rejected(path, None)
    assert_rejected(path, ["bearer", "not-a-token"])
    assert_rejected(path, ["bearer", create_refresh_token(EMAIL, "viewer")])


@pytest.mark.parametrize("path", REALTIME)
def test_realtime_accepts_signed_in_user(sessions: sessionmaker, path: str) -> None:
    protocols = ["bearer", create_access_token(EMAIL, "viewer")]
    with TestClient(app).websocket_connect(path, subprotocols=protocols) as ws:
        assert ws.accepted_subprotocol == "bearer"
        ws.send_json(PING)
        while ws.receive_json()["type"] != "system.pong":
            pass


def test_realtime_rejects_deactivated_user(sessions: sessionmaker) -> None:
    token = create_access_token(EMAIL, "viewer")
    with sessions() as db:
        user = UserRepository(db).get_by_email(EMAIL)
        assert user is not None
        user.is_active = False
        db.commit()
    assert_rejected("/api/realtime/ws/events", ["bearer", token])


def test_collaboration_answers_with_offered_subprotocol(
    sessions: sessionmaker,
) -> None:
    protocols = ["bearer", create_access_token(EMAIL, "viewer")]
    path = "/api/collaboration/ws/collaboration/w1"
    with TestClient(app).websocket_connect(path, subprotocols=protocols) as ws:
        assert ws.accepted_subprotocol == "bearer"
