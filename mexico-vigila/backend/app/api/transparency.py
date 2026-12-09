"""Observatorio de transparencia: presupuestos, contratos, auditorías, informes y resultados.

Comparar no es acusar: una variación o una diferencia NO se interpreta automáticamente como irregularidad.
"""

from __future__ import annotations

import io
import math

import pandas as pd
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field, HttpUrl, field_validator

from ..core.catalogs import TRANSPARENCY_CATEGORIES
from ..core.context import AppContext
from ..core.security import audit, clean_text, iso, utcnow
from .deps import ctx, require_roles

router = APIRouter(prefix="/api", tags=["transparencia"])

NOT_AN_IRREGULARITY = (
    "Una variación entre periodos o una diferencia entre documentos no implica por sí misma una irregularidad "
    "ni un delito. Puede deberse a cambios de programa, reclasificaciones, inflación o ajustes presupuestales. "
    "Las irregularidades solo las determinan los órganos de fiscalización y las autoridades competentes."
)


class RecordIn(BaseModel):
    entity: str = Field(min_length=2, max_length=200)
    concept: str = Field(min_length=2, max_length=300)
    category: str
    period: str = Field(pattern=r"^\d{4}(-(0[1-9]|1[0-2]|T[1-4]|S[12]))?$")
    amount: float
    unit: str = Field(min_length=1, max_length=40)
    source_title: str = Field(min_length=3, max_length=300)
    source_url: HttpUrl
    locator: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("category")
    @classmethod
    def _cat(cls, v: str) -> str:
        if v not in TRANSPARENCY_CATEGORIES:
            raise ValueError("Categoría no válida")
        return v

    @field_validator("amount")
    @classmethod
    def _amount(cls, v: float) -> float:
        if math.isnan(v) or math.isinf(v):
            raise ValueError("Cantidad no válida")
        return v

    @field_validator("source_url")
    @classmethod
    def _https(cls, v: HttpUrl) -> HttpUrl:
        if v.scheme != "https":
            raise ValueError("La fuente debe ser un enlace https")
        return v


def insert_records(c: AppContext, records: list[RecordIn], actor_id: int | None, is_demo: bool = False) -> int:
    now = iso(utcnow())
    with c.db.transaction() as conn:
        n = 0
        for r in records:
            cur = conn.execute(
                "INSERT OR IGNORE INTO transparency_records(entity, concept, category, period, amount, unit, source_title,"
                " source_url, locator, notes, is_demo, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (clean_text(r.entity), clean_text(r.concept), r.category, r.period, r.amount, clean_text(r.unit),
                 clean_text(r.source_title), str(r.source_url), clean_text(r.locator or "") or None,
                 clean_text(r.notes or "") or None, int(is_demo), now),
            )  # fmt: skip
            n += cur.rowcount
        audit(conn, actor_id, "transparency.import", detail=f"registros={n}")
    return n


@router.post("/staff/transparency/records", status_code=201)
def add_records(records: list[RecordIn], c: AppContext = Depends(ctx), user=Depends(require_roles("editor"))):
    if not records or len(records) > 5000:
        raise HTTPException(422, "Envíe entre 1 y 5000 registros")
    return {"inserted": insert_records(c, records, user["id"])}


@router.post("/staff/transparency/import-csv", status_code=201)
async def import_csv(file: UploadFile = File(...), c: AppContext = Depends(ctx), user=Depends(require_roles("editor"))):
    raw = await file.read(5 * 1024 * 1024 + 1)
    if len(raw) > 5 * 1024 * 1024:
        raise HTTPException(413, "Archivo mayor a 5 MB")
    try:
        df = pd.read_csv(io.BytesIO(raw), dtype=str).fillna("")
    except Exception as exc:
        raise HTTPException(422, "CSV no válido") from exc
    required = {"entity", "concept", "category", "period", "amount", "unit", "source_title", "source_url"}
    if not required.issubset(df.columns):
        raise HTTPException(422, f"Columnas requeridas: {', '.join(sorted(required))}")
    records, errors = [], []
    for i, row in df.iterrows():
        try:
            data = {k: (row[k] or None) for k in df.columns if k in RecordIn.model_fields}
            records.append(RecordIn(**data))
        except Exception as exc:
            errors.append({"row": int(i) + 2, "error": str(exc).splitlines()[0]})
    if errors:
        raise HTTPException(422, {"message": "Hay filas con errores; no se importó nada", "errors": errors[:50]})
    return {"inserted": insert_records(c, records, user["id"])}


def _where(c: AppContext, **filters: str | None) -> tuple[str, list]:
    sql, params = " WHERE 1=1", []
    if not c.settings.demo_data:
        sql += " AND is_demo = 0"
    for col, val in filters.items():
        if val:
            sql += f" AND {col} = ?"  # col proviene de una lista fija en el código
            params.append(val)
    return sql, params


@router.get("/transparency/facets")
def facets(c: AppContext = Depends(ctx)):
    w, p = _where(c)
    with c.db.connect() as conn:
        rows = conn.execute("SELECT DISTINCT entity, concept, category FROM transparency_records" + w, p).fetchall()  # noqa: S608
    return {
        "categories": TRANSPARENCY_CATEGORIES,
        "entities": sorted({r["entity"] for r in rows}),
        "concepts": [{"entity": r["entity"], "concept": r["concept"], "category": r["category"]} for r in rows],
        "note": NOT_AN_IRREGULARITY,
    }


@router.get("/transparency/records")
def records(entity: str | None = None, concept: str | None = None, category: str | None = None,
            c: AppContext = Depends(ctx)):  # fmt: skip
    w, p = _where(c, entity=entity, concept=concept, category=category)
    with c.db.connect() as conn:
        rows = conn.execute("SELECT * FROM transparency_records" + w + " ORDER BY entity, concept, period LIMIT 2000", p)  # noqa: S608
        items = [dict(r) | {"is_demo": bool(r["is_demo"])} for r in rows]
    return {"items": items, "note": NOT_AN_IRREGULARITY}


@router.get("/transparency/compare")
def compare(entity: str, concept: str, period_a: str, period_b: str, c: AppContext = Depends(ctx)):
    w, p = _where(c, entity=entity, concept=concept)
    with c.db.connect() as conn:
        rows = conn.execute("SELECT * FROM transparency_records" + w + " ORDER BY period", p).fetchall()  # noqa: S608
    by_period: dict[str, list[dict]] = {}
    for r in rows:
        by_period.setdefault(r["period"], []).append(dict(r))
    if period_a not in by_period or period_b not in by_period:
        raise HTTPException(404, "No hay registros para alguno de los periodos")
    a, b = by_period[period_a], by_period[period_b]
    units = {r["unit"] for r in a + b}
    out = {"entity": entity, "concept": concept, "a": a, "b": b, "note": NOT_AN_IRREGULARITY, "warnings": []}
    if len(a) > 1 or len(b) > 1:
        out["warnings"].append("Hay más de una fuente para un periodo; las cifras de fuentes distintas no se suman.")
    if len(units) > 1:
        out["warnings"].append("Las unidades no coinciden; no se calcula diferencia.")
        return out
    va, vb = a[0]["amount"], b[0]["amount"]
    out["difference"] = vb - va
    out["change_pct"] = round(100 * (vb - va) / va, 2) if va else None
    out["unit"] = units.pop()
    out["warnings"].append(
        "Las cantidades están en valores nominales (sin ajustar por inflación) salvo que la fuente indique otra cosa."
    )
    out["series"] = [{"period": k, "amount": v[0]["amount"], "sources": len(v)} for k, v in sorted(by_period.items())]
    return out
