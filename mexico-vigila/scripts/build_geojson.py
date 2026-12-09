#!/usr/bin/env python3
"""Genera data/geo/mexico_estados.geojson (32 entidades) a partir de Natural Earth (dominio público).

Uso:
  curl -L -o /tmp/ne.geojson \
    https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_admin_1_states_provinces.geojson
  python scripts/build_geojson.py /tmp/ne.geojson

Para límites oficiales use el Marco Geoestadístico del INEGI (ver docs/FUENTES_DE_DATOS.md).
La geometría se simplifica (Douglas-Peucker) para cargar rápido en teléfonos.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.core.catalogs import STATES  # noqa: E402

ISO_TO_CODE = {v["iso"]: k for k, v in STATES.items()}
ISO_TO_CODE["MX-DIF"] = "09"  # Natural Earth usa la clave anterior de la Ciudad de México
TOLERANCE = 0.01  # grados (~1 km)


def _perp(p, a, b) -> float:
    (x, y), (x1, y1), (x2, y2) = p, a, b
    dx, dy = x2 - x1, y2 - y1
    if dx == dy == 0:
        return ((x - x1) ** 2 + (y - y1) ** 2) ** 0.5
    return abs(dy * x - dx * y + x2 * y1 - y2 * x1) / (dx * dx + dy * dy) ** 0.5


def simplify(points: list, tol: float) -> list:
    if len(points) < 3:
        return points
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        s, e = stack.pop()
        idx, dmax = -1, 0.0
        for i in range(s + 1, e):
            d = _perp(points[i], points[s], points[e])
            if d > dmax:
                idx, dmax = i, d
        if dmax > tol and idx > 0:
            keep[idx] = True
            stack += [(s, idx), (idx, e)]
    return [p for p, k in zip(points, keep, strict=True) if k]


def ring(r: list) -> list | None:
    out = [[round(x, 3), round(y, 3)] for x, y in simplify(r, TOLERANCE)]
    if len(out) < 4:
        return None
    if out[0] != out[-1]:
        out.append(out[0])
    return out


def main(src: str) -> None:
    data = json.loads(Path(src).read_text("utf-8"))
    features = []
    for f in data["features"]:
        p = f["properties"]
        code = ISO_TO_CODE.get(p.get("iso_3166_2"))
        if p.get("adm0_a3") != "MEX" or not code:
            continue
        g = f["geometry"]
        polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        new_polys = []
        for poly in polys:
            rings = [ring(r) for r in poly]
            if rings[0]:
                new_polys.append([r for r in rings if r])
        features.append({
            "type": "Feature",
            "properties": {"cve_ent": code, "nombre": STATES[code]["name"], "iso": STATES[code]["iso"]},
            "geometry": {"type": "MultiPolygon", "coordinates": new_polys},
        })  # fmt: skip
    features.sort(key=lambda f: f["properties"]["cve_ent"])
    assert len(features) == 32, f"Se esperaban 32 entidades, hay {len(features)}"
    out = {
        "type": "FeatureCollection",
        "metadata": {"source": "Natural Earth 1:10m Admin 1 (dominio público), simplificado",
                     "url": "https://www.naturalearthdata.com/", "tolerance_degrees": TOLERANCE},
        "features": features,
    }  # fmt: skip
    for dest in (ROOT / "data" / "geo" / "mexico_estados.geojson", ROOT / "frontend" / "public" / "data" / "mexico_estados.geojson"):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), "utf-8")
        print(f"{dest} ({dest.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main(sys.argv[1])
