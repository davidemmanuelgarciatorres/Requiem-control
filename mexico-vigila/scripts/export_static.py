#!/usr/bin/env python3
"""Exporta la información PÚBLICA a JSON para publicar la interfaz sin servidor (GitHub Pages /
Cloudflare Pages, gratis). Nunca exporta reportes, evidencias, usuarios ni bitácoras.

Uso: python scripts/export_static.py [--out frontend/public/static-api]
Después: cd frontend && VITE_STATIC_MODE=true npm run build:static
"""

from __future__ import annotations

import argparse
import itertools
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from cryptography.fernet import Fernet  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.analysis.stats import INDICATORS  # noqa: E402
from app.core.catalogs import STATES  # noqa: E402
from app.core.config import load_settings  # noqa: E402
from app.main import create_app  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "frontend" / "public" / "static-api")
    args = ap.parse_args()
    base = load_settings()
    with tempfile.TemporaryDirectory() as tmp:
        # Base temporal: solo se carga contenido público (demostración u oficial). Los reportes no existen aquí.
        settings = type(base)(**{**base.__dict__, "env": "development", "db_path": Path(tmp) / "x.db",
                                 "storage_dir": Path(tmp) / "e", "encryption_key": Fernet.generate_key().decode()})  # fmt: skip
        client = TestClient(create_app(settings))
        out: Path = args.out
        if out.exists():
            shutil.rmtree(out)
        (out / "risk").mkdir(parents=True)
        (out / "verifications").mkdir()
        (out / "series").mkdir()

        def save(rel: str, path: str) -> dict:
            r = client.get(path)
            r.raise_for_status()
            (out / rel).write_text(json.dumps(r.json(), ensure_ascii=False, separators=(",", ":")), "utf-8")
            return r.json()

        for rel, path in {
            "meta.json": "/api/meta", "directory.json": "/api/directory", "stats-summary.json": "/api/stats/summary",
            "alerts.json": "/api/alerts", "documents.json": "/api/documents",
            "transparency-facets.json": "/api/transparency/facets", "transparency-records.json": "/api/transparency/records",
            "reports-aggregate.json": "/api/reports/aggregate", "health.json": "/api/health",
        }.items():  # fmt: skip
            save(rel, path)
        inds = sorted(INDICATORS)
        for n in range(1, len(inds) + 1):
            for combo in itertools.combinations(inds, n):
                save(f"risk/{'+'.join(combo)}.json", f"/api/stats/risk?indicators={','.join(combo)}")
        for code in STATES:
            for ind in inds:
                save(f"series/{code}-{ind}.json", f"/api/stats/series/{code}?indicator={ind}")
        vlist = save("verifications.json", "/api/verifications")
        for v in vlist["items"]:
            save(f"verifications/{v['slug']}.json", f"/api/verifications/{v['slug']}")
    print(f"Exportación pública lista en {out}")


if __name__ == "__main__":
    main()
