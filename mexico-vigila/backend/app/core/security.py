"""Contraseñas, sesiones, límites de frecuencia, auditoría y saneamiento de texto."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import sqlite3
import threading
import time
import unicodedata
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta

# --- tiempo -----------------------------------------------------------------------------------


def utcnow() -> datetime:
    return datetime.now(UTC)


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat(timespec="seconds")


# --- contraseñas (scrypt, biblioteca estándar) ------------------------------------------------

_SCRYPT = {"n": 2**15, "r": 8, "p": 1, "maxmem": 64 * 1024 * 1024}


def hash_password(password: str) -> str:
    if len(password) < 12:
        raise ValueError("La contraseña debe tener al menos 12 caracteres")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **_SCRYPT)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_b64, digest_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
    except ValueError:
        return False
    digest = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **_SCRYPT)
    return hmac.compare_digest(digest, expected)


# Hash ficticio para igualar tiempos cuando el usuario no existe.
DUMMY_HASH = hash_password("x" * 24)


# --- sesiones ---------------------------------------------------------------------------------


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_session(conn: sqlite3.Connection, user_id: int, hours: int) -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    now = utcnow()
    expires = iso(now + timedelta(hours=hours))
    conn.execute(
        "INSERT INTO sessions(token_hash, user_id, created_at, expires_at) VALUES (?,?,?,?)",
        (token_hash(token), user_id, iso(now), expires),
    )
    conn.execute("DELETE FROM sessions WHERE expires_at < ?", (iso(now),))
    return token, expires


# --- límite de frecuencia (en memoria; no guarda IPs en disco) ---------------------------------


class RateLimiter:
    """Ventana deslizante. La clave se guarda como HMAC con una sal diaria aleatoria en memoria,
    de modo que ni siquiera la memoria del proceso contiene direcciones IP en claro."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()
        self._salt = secrets.token_bytes(16)
        self._salt_day = time.strftime("%Y%m%d")

    def _key(self, bucket: str, ident: str) -> str:
        today = time.strftime("%Y%m%d")
        if today != self._salt_day:
            self._salt, self._salt_day = secrets.token_bytes(16), today
            self._hits.clear()
        return bucket + ":" + hmac.new(self._salt, ident.encode(), hashlib.sha256).hexdigest()[:24]

    def hit(self, bucket: str, ident: str, limit: int, window_s: int) -> bool:
        """Registra un intento; devuelve False si se excedió el límite."""
        now = time.monotonic()
        with self._lock:
            key = self._key(bucket, ident)
            q = self._hits[key]
            while q and now - q[0] > window_s:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


# --- auditoría ---------------------------------------------------------------------------------


def audit(
    conn: sqlite3.Connection,
    actor_id: int | None,
    action: str,
    target_type: str | None = None,
    target_id: str | int | None = None,
    detail: str | None = None,
) -> None:
    """Registra QUIÉN hizo QUÉ. Nunca guarda contenido de reportes ni datos personales."""
    conn.execute(
        "INSERT INTO audit_log(at, actor_id, action, target_type, target_id, detail) VALUES (?,?,?,?,?,?)",
        (iso(utcnow()), actor_id, action, target_type, None if target_id is None else str(target_id), detail),
    )


# --- saneamiento ------------------------------------------------------------------------------

_ALLOWED_CONTROL = {"\n", "\t"}


def clean_text(value: str) -> str:
    """Normaliza Unicode y elimina caracteres de control (excepto salto de línea y tabulador).

    No se intenta "escapar" HTML aquí: la API responde JSON y la interfaz (React) nunca inserta
    HTML crudo. El texto se conserva tal como lo escribió la persona."""
    value = unicodedata.normalize("NFC", value)
    value = "".join(ch for ch in value if ch in _ALLOWED_CONTROL or unicodedata.category(ch)[0] != "C")
    return value.strip()
