from __future__ import annotations

from fastapi import HTTPException, WebSocket
from fastapi.security import HTTPAuthorizationCredentials

from app.auth.dependencies import get_current_user
from app.auth.models import AuthSession
from app.db.session import SessionLocal

BEARER_SUBPROTOCOL = "bearer"


def offered_bearer_subprotocol(websocket: WebSocket) -> str | None:
    """Return "bearer" when the client offered it.

    Browsers drop the connection unless the server picks an offered subprotocol.
    """
    header = websocket.headers.get("sec-websocket-protocol", "")
    first = header.split(",")[0].strip().lower()
    return BEARER_SUBPROTOCOL if first == BEARER_SUBPROTOCOL else None


def authenticate_websocket(websocket: WebSocket) -> AuthSession | None:
    """Apply the HTTP sign-in rules to a "bearer, <token>" subprotocol header."""
    credentials = None
    parts = [
        part.strip()
        for part in websocket.headers.get("sec-websocket-protocol", "").split(",")
    ]
    if len(parts) == 2 and parts[0].lower() == BEARER_SUBPROTOCOL and parts[1]:
        credentials = HTTPAuthorizationCredentials(
            scheme="Bearer", credentials=parts[1]
        )
    with SessionLocal() as session:
        try:
            return get_current_user(credentials, session=session)
        except HTTPException:
            return None


async def reject_websocket(websocket: WebSocket) -> None:
    await websocket.accept(subprotocol=offered_bearer_subprotocol(websocket))
    await websocket.close(code=1008, reason="Unauthorized")
