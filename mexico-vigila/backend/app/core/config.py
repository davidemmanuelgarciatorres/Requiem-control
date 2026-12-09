"""Configuración por variables de entorno. Ningún secreto vive en el código ni en el repositorio."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]  # .../mexico-vigila
DATA_DIR = PROJECT_ROOT / "data"


def _bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "si", "sí", "on"}


def _int(name: str, default: int) -> int:
    value = os.getenv(name)
    return int(value) if value and value.strip() else default


@dataclass(frozen=True)
class Settings:
    env: str = "development"
    db_path: Path = PROJECT_ROOT / "var" / "mexico_vigila.sqlite3"
    # Evidencias cifradas: SIEMPRE fuera del repositorio en producción.
    storage_dir: Path = PROJECT_ROOT / "var" / "evidencias"
    encryption_key: str | None = None
    allowed_origins: tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")
    demo_data: bool = True
    max_upload_mb: int = 20
    max_files_per_report: int = 5
    retention_days: int = 365
    session_hours: int = 8
    report_rate_per_hour: int = 10
    login_rate_per_15min: int = 10
    k_anonymity: int = 5
    extra: dict[str, str] = field(default_factory=dict)

    @property
    def is_production(self) -> bool:
        return self.env == "production"


def load_settings() -> Settings:
    origins = os.getenv("MV_ALLOWED_ORIGINS")
    return Settings(
        env=os.getenv("MV_ENV", "development"),
        db_path=Path(os.getenv("MV_DB_PATH", str(Settings.db_path))),
        storage_dir=Path(os.getenv("MV_STORAGE_DIR", str(Settings.storage_dir))),
        encryption_key=os.getenv("MV_ENCRYPTION_KEY") or None,
        allowed_origins=tuple(o.strip() for o in origins.split(",") if o.strip())
        if origins
        else Settings.allowed_origins,
        demo_data=_bool("MV_DEMO_DATA", True),
        max_upload_mb=_int("MV_MAX_UPLOAD_MB", 20),
        max_files_per_report=_int("MV_MAX_FILES_PER_REPORT", 5),
        retention_days=_int("MV_RETENTION_DAYS", 365),
        session_hours=_int("MV_SESSION_HOURS", 8),
        report_rate_per_hour=_int("MV_REPORT_RATE_PER_HOUR", 10),
        login_rate_per_15min=_int("MV_LOGIN_RATE_PER_15MIN", 10),
        k_anonymity=_int("MV_K_ANONYMITY", 5),
    )
