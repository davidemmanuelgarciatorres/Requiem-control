#!/usr/bin/env python3
"""Convierte los datos abiertos OFICIALES de incidencia delictiva al formato de MÉXICO VIGILA.

Fuente: Secretariado Ejecutivo del Sistema Nacional de Seguridad Pública (SESNSP), "Incidencia delictiva
del fuero común" — archivo estatal (nueva metodología, 2015 en adelante), publicado en datos abiertos.
El archivo NO se incluye en el repositorio: descárguelo de la fuente oficial (ver docs/FUENTES_DE_DATOS.md).

Columnas esperadas (formato publicado por el SESNSP):
  Año, Clave_Ent, Entidad, Bien jurídico afectado, Tipo de delito, Subtipo de delito, Modalidad,
  Enero, Febrero, ..., Diciembre

Uso:
  python scripts/ingest_sesnsp.py --estatal IDEFC_NM.csv --poblacion poblacion.csv \
      [--desapariciones desapariciones.csv] [--municipal IDM_NM.csv] [--corte AAAA-MM-DD]

--poblacion: CSV con columnas state_code,year,population,source (por ejemplo, de proyecciones de CONAPO o
             del Censo de Población y Vivienda del INEGI).
--desapariciones: CSV ya normalizado (state_code,year,month,count,source) a partir de la versión pública del
             RNPDNO de la Comisión Nacional de Búsqueda, que no ofrece un archivo con el formato del SESNSP.
Los nombres de columnas y categorías del SESNSP cambian ocasionalmente: si el script falla, revise el
mapeo MAPPING y documente el cambio.
"""

from __future__ import annotations

import argparse
import json
import sys
import unicodedata
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "processed"
MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
          "noviembre", "diciembre"]  # fmt: skip
SOURCE = "SESNSP — Incidencia delictiva del fuero común"


def fold(s: str) -> str:
    s = unicodedata.normalize("NFD", str(s).strip().lower())
    return "".join(ch for ch in s if unicodedata.category(ch) != "Mn")


# indicador -> función que recibe la fila (con columnas normalizadas) y devuelve True si cuenta
MAPPING = {
    "homicidios": lambda r: fold(r["subtipo de delito"]) == "homicidio doloso",
    "extorsiones": lambda r: fold(r["tipo de delito"]) == "extorsion",
    "robos": lambda r: fold(r["tipo de delito"]).startswith("robo"),
}


def _read(path: Path) -> pd.DataFrame:
    for enc in ("utf-8", "latin-1"):
        try:
            df = pd.read_csv(path, encoding=enc, dtype=str)
            break
        except UnicodeDecodeError:
            continue
    df.columns = [fold(c) for c in df.columns]
    return df


def tidy(df: pd.DataFrame, code_col: str, extra: list[str]) -> pd.DataFrame:
    df = df.rename(columns={"ano": "year", "año": "year"})
    missing = [m for m in MONTHS if m not in df.columns]
    if missing or "year" not in df.columns:
        sys.exit(f"Formato inesperado. Faltan columnas: {missing or ['Año']}. Columnas: {list(df.columns)}")
    rows = []
    for indicator, rule in MAPPING.items():
        sub = df[df.apply(rule, axis=1)]
        long = sub.melt(id_vars=["year", code_col, *extra], value_vars=MONTHS, var_name="month_name", value_name="count")
        long["count"] = pd.to_numeric(long["count"].str.replace(",", ""), errors="coerce")
        long["month"] = long["month_name"].map({m: i + 1 for i, m in enumerate(MONTHS)})
        g = long.groupby(["year", code_col, *extra, "month"], dropna=False)["count"].sum(min_count=1).reset_index()
        g["indicator"] = indicator
        rows.append(g)
    return pd.concat(rows)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--estatal", type=Path, required=True)
    ap.add_argument("--poblacion", type=Path, required=True)
    ap.add_argument("--desapariciones", type=Path)
    ap.add_argument("--municipal", type=Path)
    ap.add_argument("--corte", help="Fecha de corte de la publicación oficial (AAAA-MM-DD)")
    ap.add_argument("--url", help="URL oficial de donde se descargó el archivo")
    ap.add_argument("--out", type=Path, default=OUT, help="Carpeta de salida (por omisión data/processed)")
    args = ap.parse_args()
    out = args.out
    out.mkdir(parents=True, exist_ok=True)

    est = tidy(_read(args.estatal), "clave_ent", [])
    est["state_code"] = est["clave_ent"].astype(str).str.zfill(2)
    est["source"] = SOURCE
    est["year"] = est["year"].astype(int)
    frames = [est[["state_code", "year", "month", "indicator", "count", "source"]]]
    if args.desapariciones:
        d = pd.read_csv(args.desapariciones, dtype={"state_code": str})
        d["indicator"] = "desapariciones"
        frames.append(d[["state_code", "year", "month", "indicator", "count", "source"]])
    state = pd.concat(frames)
    state["count"] = state["count"].astype("Int64")
    state.to_csv(out / "incidencia_estatal.csv", index=False)

    pop = pd.read_csv(args.poblacion, dtype={"state_code": str})
    if not {"state_code", "year", "population", "source"} <= set(pop.columns):
        sys.exit("El archivo de población requiere columnas state_code,year,population,source")
    pop.to_csv(out / "poblacion_estatal.csv", index=False)

    if args.municipal:
        mun = tidy(_read(args.municipal), "cve. municipio", ["municipio", "clave_ent"])
        mun = mun.rename(columns={"cve. municipio": "mun_code", "municipio": "mun_name"})
        mun["state_code"] = mun["clave_ent"].astype(str).str.zfill(2)
        mun[["state_code", "mun_code", "mun_name", "year", "month", "indicator", "count"]].to_csv(
            out / "incidencia_municipal.csv", index=False)  # fmt: skip

    meta = {"is_demo": False, "updated_at": args.corte,
            "sources": [{"name": SOURCE, "url": args.url, "cut_date": args.corte}]}  # fmt: skip
    (out / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), "utf-8")
    print(f"Listo: {len(state)} filas estatales en {out}. Reinicie la API para cargarlas.")


if __name__ == "__main__":
    main()
