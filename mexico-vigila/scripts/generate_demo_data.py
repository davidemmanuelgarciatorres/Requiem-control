#!/usr/bin/env python3
"""Genera el conjunto de DEMOSTRACIÓN — DATOS FICTICIOS — usado en desarrollo y pruebas.

Las cifras se producen con un generador pseudoaleatorio de semilla fija. NO provienen de ninguna
institución y NO describen la realidad de ningún estado. La interfaz muestra un aviso permanente
mientras se usen. Para datos reales: scripts/ingest_sesnsp.py y docs/FUENTES_DE_DATOS.md.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.core.catalogs import STATES  # noqa: E402

OUT = ROOT / "data" / "demo"
SOURCE = "DATOS FICTICIOS DE DEMOSTRACIÓN"
SEED = 20260101
INDICATORS = {"homicidios": 2.0, "desapariciones": 0.9, "extorsiones": 0.8, "robos": 60.0}  # tasa mensual base /100k


def main() -> None:
    rng = np.random.default_rng(SEED)
    OUT.mkdir(parents=True, exist_ok=True)
    pop_rows, rows = [], []
    for code in STATES:
        population = int(rng.uniform(0.7e6, 17e6))
        pop_rows.append({"state_code": code, "year": 2025, "population": population, "source": SOURCE})
        for indicator, base in INDICATORS.items():
            multiplier = float(np.exp(rng.normal(0, 0.7)))
            drift = float(rng.normal(0, 0.01))
            for i, (year, month) in enumerate((y, m) for y in (2023, 2024, 2025) for m in range(1, 13)):
                lam = population / 1e5 * base * multiplier * (1 + drift) ** i
                count: float | None = float(rng.poisson(max(lam, 0.01)))
                # Algunos meses faltantes a propósito para ejercitar "Información insuficiente".
                if code in {"04", "18"} and indicator == "desapariciones" and i % 3 == 0:
                    count = None
                rows.append({"state_code": code, "year": year, "month": month, "indicator": indicator,
                             "count": count, "source": SOURCE})  # fmt: skip
    df = pd.DataFrame(rows)
    df["count"] = df["count"].astype("Int64")
    df.to_csv(OUT / "incidencia_estatal_demo.csv", index=False)
    pop = pd.DataFrame(pop_rows)
    # Un estado sin población a propósito (prueba de "Información insuficiente").
    pop[pop["state_code"] != "06"].to_csv(OUT / "poblacion_estatal_demo.csv", index=False)
    meta = {
        "is_demo": True,
        "updated_at": "2026-01-01",
        "sources": [{"name": SOURCE, "url": None,
                     "note": "Generado con scripts/generate_demo_data.py (semilla fija). No usar para decisiones."}],
    }  # fmt: skip
    (OUT / "metadata_demo.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", "utf-8")
    print(f"Demostración escrita en {OUT} ({len(df)} filas)")


if __name__ == "__main__":
    main()
