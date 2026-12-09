"""Consulta pública: catálogos, directorio, estadísticas, riesgo territorial y alertas."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, HttpUrl

from ..analysis import stats
from ..core import catalogs
from ..core.context import AppContext, public_directory
from ..core.security import audit, clean_text, iso, utcnow
from .deps import ctx, require_roles

router = APIRouter(prefix="/api", tags=["consulta"])


@router.get("/health")
def health(c: AppContext = Depends(ctx)):
    with c.db.connect() as conn:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
    return {"status": "ok", "schema_version": version, "demo_data": c.dataset.is_demo}


@router.get("/meta")
def meta(c: AppContext = Depends(ctx)):
    return {
        "states": [{"code": k, **v} for k, v in catalogs.STATES.items()],
        "report_categories": catalogs.REPORT_CATEGORIES,
        "urgency": catalogs.URGENCY,
        "report_status": catalogs.REPORT_STATUS,
        "source_types": catalogs.SOURCE_TYPES,
        "venue_types": catalogs.VENUE_TYPES,
        "claim_kinds": catalogs.CLAIM_KINDS,
        "ratings": catalogs.RATINGS,
        "rating_definitions": catalogs.RATING_DEFINITIONS,
        "transparency_categories": catalogs.TRANSPARENCY_CATEGORIES,
        "alert_kinds": catalogs.ALERT_KINDS,
        "document_types": catalogs.DOCUMENT_TYPES,
        "document_publishers": catalogs.DOCUMENT_PUBLISHERS,
        "indicators": stats.INDICATORS,
        "risk_levels": stats.RISK_LEVELS,
        "dataset": {
            "is_demo": c.dataset.is_demo,
            "sources": c.dataset.sources,
            "updated_at": c.dataset.updated_at,
            "available_sources": stats.sources_available(c.dataset),
            "latest_period": "{:04d}-{:02d}".format(*p) if (p := stats.latest_period(c.dataset)) else None,
        },
        "limits": {"max_upload_mb": c.settings.max_upload_mb, "max_files_per_report": c.settings.max_files_per_report},
    }


@router.get("/directory")
def directory(state: str | None = None, category: str | None = None, c: AppContext = Depends(ctx)):
    items = public_directory(c.directory)
    if state:
        items = [i for i in items if i["state_code"] in (None, state)]
    if category:
        items = [i for i in items if i["category"] == category]
    return {"updated_at": c.directory["updated_at"], "policy": c.directory["verification_policy"], "items": items}


def _parse_period(value: str | None) -> tuple[int, int] | None:
    if not value:
        return None
    try:
        y, m = value.split("-")
        y_i, m_i = int(y), int(m)
    except ValueError as exc:
        raise HTTPException(422, "Periodo con formato AAAA-MM") from exc
    if not (1 <= m_i <= 12 and 1990 <= y_i <= 2100):
        raise HTTPException(422, "Periodo fuera de rango")
    return y_i, m_i


@router.get("/stats/summary")
def stats_summary(months: int = Query(12, ge=1, le=60), c: AppContext = Depends(ctx)):
    return stats.national_summary(c.dataset, months)


@router.get("/stats/risk")
def stats_risk(
    indicators: str = "homicidios",
    end: str | None = None,
    months: int = Query(12, ge=3, le=60),
    source: str | None = None,
    c: AppContext = Depends(ctx),
):
    wanted = [i.strip() for i in indicators.split(",") if i.strip()]
    if any(i not in stats.INDICATORS for i in wanted):
        raise HTTPException(422, "Indicador no válido")
    return stats.state_risk(c.dataset, wanted, _parse_period(end), months, source)


@router.get("/stats/series/{state_code}")
def stats_series(state_code: str, indicator: str = "homicidios", c: AppContext = Depends(ctx)):
    if state_code not in catalogs.STATES or indicator not in stats.INDICATORS:
        raise HTTPException(422, "Parámetros no válidos")
    return {"state_code": state_code, "indicator": indicator, "series": stats.state_series(c.dataset, state_code, indicator),
            "is_demo": c.dataset.is_demo}  # fmt: skip


@router.get("/stats/municipal/{state_code}")
def stats_municipal(state_code: str, indicator: str = "homicidios", months: int = Query(12, ge=1, le=60),
                    c: AppContext = Depends(ctx)):  # fmt: skip
    if state_code not in catalogs.STATES or indicator not in stats.INDICATORS:
        raise HTTPException(422, "Parámetros no válidos")
    return stats.municipal_table(c.dataset, state_code, indicator, months)


# --- alertas oficiales (cargadas por el equipo editorial, siempre con enlace a la fuente) --------


@router.get("/alerts")
def alerts(state: str | None = None, kind: str | None = None, c: AppContext = Depends(ctx)):
    sql, params = "SELECT * FROM alerts WHERE 1=1", []
    if not c.settings.demo_data:
        sql += " AND is_demo = 0"
    if state:
        sql += " AND (state_code = ? OR state_code IS NULL)"
        params.append(state)
    if kind:
        sql += " AND kind = ?"
        params.append(kind)
    sql += " ORDER BY issued_on DESC LIMIT 100"
    with c.db.connect() as conn:
        rows = conn.execute(sql, params).fetchall()
    return {"items": [dict(r) | {"is_demo": bool(r["is_demo"])} for r in rows]}


class AlertIn(BaseModel):
    title: str = Field(min_length=5, max_length=200)
    issuer: str = Field(min_length=2, max_length=200)
    kind: str
    state_code: str | None = None
    issued_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    expires_on: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    url: HttpUrl
    summary: str | None = Field(default=None, max_length=1000)


@router.post("/staff/alerts", status_code=201)
def create_alert(body: AlertIn, c: AppContext = Depends(ctx), user=Depends(require_roles("editor"))):
    if body.kind not in catalogs.ALERT_KINDS or (body.state_code and body.state_code not in catalogs.STATES):
        raise HTTPException(422, "Tipo o estado no válido")
    if body.url.scheme != "https":
        raise HTTPException(422, "La fuente debe ser un enlace https")
    with c.db.transaction() as conn:
        cur = conn.execute(
            "INSERT INTO alerts(title, issuer, kind, state_code, issued_on, expires_on, url, summary, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (clean_text(body.title), clean_text(body.issuer), body.kind, body.state_code, body.issued_on, body.expires_on,
             str(body.url), clean_text(body.summary or ""), iso(utcnow())),
        )  # fmt: skip
        audit(conn, user["id"], "alert.created", "alert", cur.lastrowid)
    return {"id": cur.lastrowid}
