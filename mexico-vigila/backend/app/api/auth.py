"""Cuentas del equipo (moderación, edición, administración). La ciudadanía NO necesita cuenta."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from ..core.context import AppContext
from ..core.retention import purge_expired
from ..core.security import (
    DUMMY_HASH,
    audit,
    hash_password,
    iso,
    new_session,
    token_hash,
    utcnow,
    verify_password,
)
from .deps import client_id, ctx, current_user, require_roles

router = APIRouter(prefix="/api", tags=["equipo"])

MAX_FAILED = 5
LOCK_MINUTES = 15


class LoginIn(BaseModel):
    username: str = Field(min_length=3, max_length=60)
    password: str = Field(min_length=1, max_length=200)


@router.post("/auth/login")
def login(body: LoginIn, request: Request, c: AppContext = Depends(ctx)):
    if not c.limiter.hit("login", client_id(request), c.settings.login_rate_per_15min, 900):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Demasiados intentos. Espere 15 minutos.")
    now = utcnow()
    with c.db.transaction() as conn:
        user = conn.execute("SELECT * FROM users WHERE username = ?", (body.username,)).fetchone()
        if user is None:
            verify_password(body.password, DUMMY_HASH)  # mismo tiempo de respuesta
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Usuario o contraseña incorrectos")
        if user["locked_until"] and user["locked_until"] > iso(now):
            raise HTTPException(status.HTTP_423_LOCKED, "Cuenta bloqueada temporalmente por intentos fallidos")
        if not user["active"] or not verify_password(body.password, user["password_hash"]):
            failed = user["failed_logins"] + 1
            locked = iso(now + timedelta(minutes=LOCK_MINUTES)) if failed >= MAX_FAILED else None
            conn.execute(
                "UPDATE users SET failed_logins = ?, locked_until = ? WHERE id = ?",
                (0 if locked else failed, locked, user["id"]),
            )
            audit(conn, user["id"], "auth.failed")
            # Se confirma la transacción para que el contador persista; después se rechaza.
            fail = True
        else:
            fail = False
            conn.execute("UPDATE users SET failed_logins = 0, locked_until = NULL WHERE id = ?", (user["id"],))
            token, expires = new_session(conn, user["id"], c.settings.session_hours)
            audit(conn, user["id"], "auth.login")
    if fail:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Usuario o contraseña incorrectos")
    return {"token": token, "expires_at": expires, "user": {"username": user["username"], "role": user["role"]}}


@router.post("/auth/logout")
def logout(request: Request, user=Depends(current_user), c: AppContext = Depends(ctx)):
    token = request.headers["authorization"].split(" ", 1)[1].strip()
    with c.db.transaction() as conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash(token),))
        audit(conn, user["id"], "auth.logout")
    return {"ok": True}


@router.get("/auth/me")
def me(user=Depends(current_user)):
    return {"username": user["username"], "role": user["role"]}


class UserIn(BaseModel):
    username: str = Field(min_length=3, max_length=60, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=12, max_length=200)
    role: str = Field(pattern=r"^(admin|moderador|editor)$")


@router.post("/admin/users", status_code=201)
def create_user(body: UserIn, c: AppContext = Depends(ctx), admin=Depends(require_roles("admin"))):
    with c.db.transaction() as conn:
        if conn.execute("SELECT 1 FROM users WHERE username = ?", (body.username,)).fetchone():
            raise HTTPException(409, "El usuario ya existe")
        cur = conn.execute(
            "INSERT INTO users(username, password_hash, role, created_at) VALUES (?,?,?,?)",
            (body.username, hash_password(body.password), body.role, iso(utcnow())),
        )
        audit(conn, admin["id"], "user.created", "user", cur.lastrowid, body.role)
    return {"id": cur.lastrowid, "username": body.username, "role": body.role}


@router.get("/admin/users")
def list_users(c: AppContext = Depends(ctx), admin=Depends(require_roles("admin"))):
    with c.db.connect() as conn:
        rows = conn.execute("SELECT id, username, role, active, created_at FROM users ORDER BY id").fetchall()
    return {"items": [dict(r) for r in rows]}


@router.post("/admin/users/{user_id}/deactivate")
def deactivate(user_id: int, c: AppContext = Depends(ctx), admin=Depends(require_roles("admin"))):
    if user_id == admin["id"]:
        raise HTTPException(409, "No puede desactivar su propia cuenta")
    with c.db.transaction() as conn:
        conn.execute("UPDATE users SET active = 0 WHERE id = ?", (user_id,))
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        audit(conn, admin["id"], "user.deactivated", "user", user_id)
    return {"ok": True}


@router.get("/admin/audit")
def audit_log(limit: int = 200, c: AppContext = Depends(ctx), admin=Depends(require_roles("admin"))):
    limit = max(1, min(limit, 1000))
    with c.db.connect() as conn:
        rows = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.post("/admin/retention/purge")
def purge(c: AppContext = Depends(ctx), admin=Depends(require_roles("admin"))):
    return purge_expired(c, admin["id"])
