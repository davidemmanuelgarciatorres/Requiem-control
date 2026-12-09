from __future__ import annotations

import sqlite3

from fastapi import Depends, HTTPException, Request, status

from ..core.context import AppContext
from ..core.security import iso, token_hash, utcnow


def ctx(request: Request) -> AppContext:
    return request.app.state.ctx


def client_id(request: Request) -> str:
    """Identificador para limitar frecuencia. Solo vive en memoria (HMAC con sal diaria).
    Detrás de un proxy de confianza, configure uvicorn con --proxy-headers."""
    return request.client.host if request.client else "desconocido"


def current_user(request: Request, c: AppContext = Depends(ctx)) -> sqlite3.Row:
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Se requiere iniciar sesión")
    token = header.split(" ", 1)[1].strip()
    with c.db.connect() as conn:
        row = conn.execute(
            "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id "
            "WHERE s.token_hash = ? AND s.expires_at > ? AND u.active = 1",
            (token_hash(token), iso(utcnow())),
        ).fetchone()
    if row is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sesión inválida o expirada")
    return row


def require_roles(*roles: str):
    def checker(user: sqlite3.Row = Depends(current_user)) -> sqlite3.Row:
        if user["role"] != "admin" and user["role"] not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "No tiene permiso para esta acción")
        return user

    return checker
