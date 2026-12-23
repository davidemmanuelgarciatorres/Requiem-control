"""Órdenes de terminal: booths serve | pair | backup | restore."""

import argparse
import shutil
import sqlite3
import sys
from pathlib import Path

import uvicorn

from booths import clock
from booths.api import create_app
from booths.config import Config
from booths.core.app import Core
from booths.db import DB
from booths.security import Sessions


def _show(code: str) -> None:
    print(f"\n  Código de emparejamiento: {code[:4]}-{code[4:]}  (vale 15 minutos y un solo uso)\n", flush=True)


def _serve(config: Config) -> None:
    core = Core(config)
    print(f"BOOTHS en http://{config.host}:{config.port}   datos: {config.data_dir}")
    if config.host not in ("127.0.0.1", "localhost", "::1"):
        print("AVISO: escucha fuera de este equipo sin cifrado propio. Usa Tailscale o un túnel HTTPS (ver docs).")
    if not core.sessions.all():
        _show(core.sessions.new_code())
    uvicorn.run(create_app(core=core), host=config.host, port=config.port, log_level="warning")


def _restore(config: Config, source: Path) -> None:
    check = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    try:
        if (
            check.execute("PRAGMA quick_check").fetchone()[0] != "ok"
            or not check.execute("SELECT 1 FROM sqlite_master WHERE name='conversations'").fetchone()
        ):
            sys.exit("Esa copia está dañada o no es de BOOTHS.")
    finally:
        check.close()
    current = config.data_dir / "booths.db"
    if current.exists():
        saved = config.data_dir / "backups" / f"antes-de-restaurar-{clock.now():%Y%m%d-%H%M%S}.db"
        db = DB(current)
        db.backup(saved)
        db.close()
        print(f"Estado actual guardado en {saved}")
    for suffix in ("-wal", "-shm"):
        Path(f"{current}{suffix}").unlink(missing_ok=True)
    config.data_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, current)
    DB(current).close()  # aplica migraciones pendientes
    print("Restaurado.")


def main() -> None:
    parser = argparse.ArgumentParser(prog="booths", description="BOOTHS, tu asistente personal")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="arranca el servidor")
    serve.add_argument("--host")
    serve.add_argument("--port", type=int)
    sub.add_parser("pair", help="genera un código para otro dispositivo")
    sub.add_parser("backup", help="crea una copia de seguridad")
    restore = sub.add_parser("restore", help="restaura una copia (con el servidor parado)")
    restore.add_argument("file", type=Path)
    a = parser.parse_args()
    config = Config()
    if a.command == "serve":
        config = config.model_copy(update={k: v for k, v in (("host", a.host), ("port", a.port)) if v})
        _serve(config)
    elif a.command == "pair":
        db = DB(config.data_dir / "booths.db")
        _show(Sessions(db).new_code())
        db.close()
    elif a.command == "backup":
        print(Core(config).backup())
    else:
        _restore(config, a.file)


if __name__ == "__main__":
    main()
