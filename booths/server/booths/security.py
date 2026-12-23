"""Seguridad: cifrado de credenciales, emparejamiento de dispositivos, sesiones y registro de operaciones."""

import hashlib
import os
import secrets
import time
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from booths import clock
from booths.db import DB, Row, dumps, new_id

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # sin caracteres que se confundan
PAIR_TTL_SECONDS = 15 * 60
MAX_FAILED_PAIRINGS = 10
FAILED_WINDOW_SECONDS = 10 * 60


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def audit(db: DB, actor: str, event: str, **detail: Any) -> None:
    db.insert("audit", {"ts": clock.iso(), "actor": actor, "event": event, "detail": dumps(detail)})


def log_error(db: DB, component: str, message: str) -> None:
    db.insert("errors", {"ts": clock.iso(), "component": component, "message": message[:1000]})


class Vault:
    """Credenciales cifradas (Fernet). La API solo permite escribirlas o borrarlas, nunca leerlas."""

    def __init__(self, db: DB, data_dir: Path, master_key: str | None) -> None:
        self.db = db
        self._fernet = Fernet((master_key or self._load_key(data_dir / "master.key")).encode())

    @staticmethod
    def _load_key(path: Path) -> str:
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(Fernet.generate_key().decode())
        return path.read_text().strip()

    def set(self, name: str, value: str) -> None:
        self.db.run(
            "INSERT INTO secrets(name, cipher, updated_at) VALUES(?,?,?) "
            "ON CONFLICT(name) DO UPDATE SET cipher=excluded.cipher, updated_at=excluded.updated_at",
            name, self._fernet.encrypt(value.encode()), clock.iso(),
        )  # fmt: skip

    def get(self, name: str) -> str | None:
        cipher = self.db.value("SELECT cipher FROM secrets WHERE name=?", name)
        if cipher is None:
            return None
        try:
            return self._fernet.decrypt(cipher).decode()
        except InvalidToken:
            log_error(self.db, "vault", f"No se puede descifrar «{name}»: la clave maestra cambió.")
            return None

    def delete(self, name: str) -> bool:
        return self.db.run("DELETE FROM secrets WHERE name=?", name) > 0

    def names(self) -> list[str]:
        return [r["name"] for r in self.db.all("SELECT name FROM secrets ORDER BY name")]


class PairingError(Exception):
    pass


class Sessions:
    """Cada dispositivo se empareja con un código de un solo uso y recibe un token revocable."""

    def __init__(self, db: DB) -> None:
        self.db = db
        self._failures: list[float] = []

    def new_code(self) -> str:
        code = "".join(secrets.choice(ALPHABET) for _ in range(8))
        self.db.run(
            "INSERT INTO settings(key, value) VALUES('_pairing', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            dumps({"hash": _hash(code), "expires": time.time() + PAIR_TTL_SECONDS}),
        )
        return code

    def pair(self, code: str, name: str) -> tuple[str, Row]:
        import json

        t = time.time()
        self._failures = [f for f in self._failures if t - f < FAILED_WINDOW_SECONDS]
        if len(self._failures) >= MAX_FAILED_PAIRINGS:
            raise PairingError("Demasiados intentos. Espera unos minutos.")
        with self.db.tx():
            raw = self.db.value("SELECT value FROM settings WHERE key='_pairing'")
            saved = json.loads(raw) if raw else None
            clean = code.strip().upper().replace("-", "").replace(" ", "")
            if not saved or saved["expires"] < t or not secrets.compare_digest(saved["hash"], _hash(clean)):
                self._failures.append(t)
                raise PairingError("Código incorrecto o caducado. Genera otro con «booths pair».")
            self.db.run("DELETE FROM settings WHERE key='_pairing'")
            token = secrets.token_urlsafe(32)
            row: Row = {
                "id": new_id(), "name": name.strip()[:60] or "Dispositivo", "token_hash": _hash(token),
                "created_at": clock.iso(), "last_seen": clock.iso(), "revoked_at": None,
            }  # fmt: skip
            self.db.insert("sessions", row)
            audit(self.db, row["name"], "session.paired", session=row["id"])
        return token, row

    def verify(self, token: str) -> Row | None:
        row = self.db.one("SELECT * FROM sessions WHERE token_hash=? AND revoked_at IS NULL", _hash(token))
        if row and (clock.now() - clock.parse(row["last_seen"])).total_seconds() > 60:
            self.db.update("sessions", row["id"], {"last_seen": clock.iso()})
        return row

    def all(self) -> list[Row]:
        return self.db.all(
            "SELECT id, name, created_at, last_seen FROM sessions WHERE revoked_at IS NULL ORDER BY last_seen DESC"
        )

    def revoke(self, id_: str, actor: str) -> bool:
        ok = self.db.run("UPDATE sessions SET revoked_at=? WHERE id=? AND revoked_at IS NULL", clock.iso(), id_) > 0
        if ok:
            audit(self.db, actor, "session.revoked", session=id_)
        return ok
