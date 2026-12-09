#!/usr/bin/env python3
"""Crea una cuenta del equipo. La contraseña se pide de forma interactiva (no queda en el historial).

Uso: python scripts/create_user.py <usuario> <admin|moderador|editor>
"""

from __future__ import annotations

import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.core.config import load_settings  # noqa: E402
from app.core.db import Database  # noqa: E402
from app.core.security import audit, hash_password, iso, utcnow  # noqa: E402


def main() -> None:
    if len(sys.argv) != 3 or sys.argv[2] not in {"admin", "moderador", "editor"}:
        sys.exit(__doc__)
    username, role = sys.argv[1], sys.argv[2]
    password = getpass.getpass("Contraseña (mínimo 12 caracteres): ")
    if password != getpass.getpass("Repita la contraseña: "):
        sys.exit("Las contraseñas no coinciden.")
    db = Database(load_settings().db_path)
    db.migrate()
    with db.transaction() as conn:
        cur = conn.execute(
            "INSERT INTO users(username, password_hash, role, created_at) VALUES (?,?,?,?)",
            (username, hash_password(password), role, iso(utcnow())),
        )
        audit(conn, None, "user.created_cli", "user", cur.lastrowid, role)
    print(f"Cuenta «{username}» creada con rol {role}.")


if __name__ == "__main__":
    main()
