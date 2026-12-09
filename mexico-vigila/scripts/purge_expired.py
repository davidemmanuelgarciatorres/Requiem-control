#!/usr/bin/env python3
"""Aplica la política de retención (ejecutar diariamente con cron o un temporizador de systemd)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.core.config import load_settings  # noqa: E402
from app.core.context import AppContext  # noqa: E402
from app.core.retention import purge_expired  # noqa: E402

if __name__ == "__main__":
    print(purge_expired(AppContext.build(load_settings())))
