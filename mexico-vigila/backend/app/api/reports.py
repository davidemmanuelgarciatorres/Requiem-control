"""Reportes ciudadanos: registro anónimo, seguimiento por código y moderación con control de acceso.

Un registro aquí NO es una denuncia formal ni una acusación: no llega automáticamente a ninguna autoridad.
Nada de lo que se registra se publica. Solo se exponen conteos agregados con umbral de anonimato.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel, Field, ValidationError, field_validator

from ..analysis.report_classifier import PERSONAL_DATA_HINT, detect_personal_data, suggest_category
from ..core.catalogs import REPORT_CATEGORIES, REPORT_STATUS, STATES, STATUS_TRANSITIONS, URGENCY
from ..core.context import AppContext
from ..core.crypto import random_code
from ..core.evidence import EvidenceRejected, process_and_store, read_evidence
from ..core.security import audit, clean_text, iso, utcnow
from .deps import client_id, ctx, require_roles

router = APIRouter(prefix="/api", tags=["reportes"])

NOT_A_COMPLAINT = (
    "Este registro NO es una denuncia formal y NO se envía automáticamente a ninguna autoridad. "
    "Para que una autoridad investigue, presente una denuncia ante el Ministerio Público o llame al 089 (anónimo)."
)
EMERGENCY = "Si alguien está en peligro ahora, llame al 911 de inmediato. Este sistema no atiende emergencias."
DO_NOT_INVESTIGATE = (
    "Por su seguridad, no siga, vigile ni confronte a personas sospechosas, y no comparta este reporte en redes sociales."
)


class ReportIn(BaseModel):
    state_code: str
    municipality: str | None = Field(default=None, max_length=120)
    locality: str | None = Field(default=None, max_length=200)
    incident_date: date
    category: str
    description: str = Field(min_length=20, max_length=5000)
    urgency: str
    victims_at_risk: bool
    acknowledgement: bool

    @field_validator("state_code")
    @classmethod
    def _state(cls, v: str) -> str:
        if v not in STATES:
            raise ValueError("Estado no válido")
        return v

    @field_validator("category")
    @classmethod
    def _category(cls, v: str) -> str:
        if v not in REPORT_CATEGORIES:
            raise ValueError("Tipo de incidente no válido")
        return v

    @field_validator("urgency")
    @classmethod
    def _urgency(cls, v: str) -> str:
        if v not in URGENCY:
            raise ValueError("Nivel de urgencia no válido")
        return v

    @field_validator("incident_date")
    @classmethod
    def _date(cls, v: date) -> date:
        if v > date.today():
            raise ValueError("La fecha no puede ser futura")
        if v.year < 1990:
            raise ValueError("Fecha fuera de rango")
        return v

    @field_validator("municipality", "locality", "description")
    @classmethod
    def _clean(cls, v: str | None) -> str | None:
        return clean_text(v) if v else None

    @field_validator("acknowledgement")
    @classmethod
    def _ack(cls, v: bool) -> bool:
        if not v:
            raise ValueError("Debe confirmar que entiende que esto no es una denuncia formal")
        return v


def _errors(exc: ValidationError) -> list[dict]:
    return [{"field": ".".join(str(p) for p in e["loc"]), "message": e["msg"].removeprefix("Value error, ")}
            for e in exc.errors()]  # fmt: skip


@router.post("/reports", status_code=status.HTTP_201_CREATED)
async def create_report(
    request: Request,
    state_code: str = Form(...),
    incident_date: str = Form(...),
    category: str = Form(...),
    description: str = Form(...),
    urgency: str = Form(...),
    victims_at_risk: bool = Form(False),
    acknowledgement: bool = Form(False),
    municipality: str | None = Form(None),
    locality: str | None = Form(None),
    files: list[UploadFile] = File(default_factory=list),
    c: AppContext = Depends(ctx),
):
    if not c.limiter.hit("report", client_id(request), c.settings.report_rate_per_hour, 3600):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Demasiados registros en poco tiempo. Intente más tarde.")
    try:
        data = ReportIn(
            state_code=state_code, municipality=municipality, locality=locality, incident_date=incident_date,
            category=category, description=description, urgency=urgency, victims_at_risk=victims_at_risk,
            acknowledgement=acknowledgement,
        )  # fmt: skip
    except ValidationError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, _errors(exc)) from exc

    files = [f for f in files if f.filename]
    if len(files) > c.settings.max_files_per_report:
        raise HTTPException(422, f"Máximo {c.settings.max_files_per_report} archivos por registro")
    max_bytes = c.settings.max_upload_mb * 1024 * 1024
    stored = []
    try:
        for f in files:
            raw = await f.read(max_bytes + 1)
            stored.append(process_and_store(raw, c.settings.storage_dir, c.cipher, max_bytes))
    except EvidenceRejected as exc:
        from ..core.evidence import secure_delete

        for s in stored:
            secure_delete(c.settings.storage_dir, s.stored_name)
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, [{"field": "files", "message": str(exc)}]) from exc

    code = random_code()
    now = iso(utcnow())
    public_ref = "MV-" + random_code(groups=2)
    suggestion = suggest_category(data.description)
    with c.db.transaction() as conn:
        cur = conn.execute(
            "INSERT INTO reports(public_ref, followup_hash, state_code, municipality_enc, locality_enc, incident_date,"
            " category, description_enc, urgency, victims_at_risk, status, suggested_category, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (public_ref, c.cipher.fingerprint(code), data.state_code, c.cipher.encrypt_text(data.municipality),
             c.cipher.encrypt_text(data.locality), data.incident_date.isoformat(), data.category,
             c.cipher.encrypt_text(data.description), data.urgency, int(data.victims_at_risk), "informacion_inicial",
             suggestion["category"], now, now),
        )  # fmt: skip
        report_id = cur.lastrowid
        conn.execute(
            "INSERT INTO report_history(report_id, status, public_note_enc, at) VALUES (?,?,?,?)",
            (report_id, "informacion_inicial", c.cipher.encrypt_text("Registro recibido."), now),
        )
        for s in stored:
            conn.execute(
                "INSERT INTO evidence(report_id, stored_name, kind, mime, size, sha256, metadata_stripped, created_at)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (report_id, s.stored_name, s.kind, s.mime, s.size, s.sha256, int(s.metadata_stripped), now),
            )
        audit(conn, None, "report.created", "report", report_id)

    urgent = data.urgency in {"alta", "critica"} or data.victims_at_risk
    warnings = [PERSONAL_DATA_HINT[k] + " Si no es necesario, evite incluir datos que identifiquen a personas."
                for k in detect_personal_data(data.description)]  # fmt: skip
    if any(s.kind == "video" for s in stored):
        warnings.append("Los videos se guardan cifrados pero sus metadatos (por ejemplo, ubicación) no se eliminan.")
    return {
        "public_ref": public_ref,
        "followup_code": code,
        "status": "informacion_inicial",
        "status_label": REPORT_STATUS["informacion_inicial"],
        "evidence_received": len(stored),
        "is_formal_complaint": False,
        "notice": NOT_A_COMPLAINT,
        "safety": DO_NOT_INVESTIGATE,
        "emergency": EMERGENCY if urgent else None,
        "warnings": warnings,
    }


class FollowupIn(BaseModel):
    code: str = Field(min_length=8, max_length=40)


@router.post("/reports/followup")
def followup(body: FollowupIn, request: Request, c: AppContext = Depends(ctx)):
    """Consulta de estado por código. El código viaja en el cuerpo (no en la URL ni en bitácoras)."""
    if not c.limiter.hit("followup", client_id(request), 20, 900):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Demasiados intentos. Intente más tarde.")
    with c.db.connect() as conn:
        row = conn.execute("SELECT * FROM reports WHERE followup_hash = ?", (c.cipher.fingerprint(body.code),)).fetchone()
        if row is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Código no encontrado")
        history = conn.execute(
            "SELECT status, public_note_enc, at FROM report_history WHERE report_id = ? ORDER BY id", (row["id"],)
        ).fetchall()
    return {
        "public_ref": row["public_ref"],
        "status": row["status"],
        "status_label": REPORT_STATUS[row["status"]],
        "category_label": REPORT_CATEGORIES[row["category"]],
        "received_on": row["created_at"][:10],
        "history": [{"status": h["status"], "status_label": REPORT_STATUS[h["status"]], "at": h["at"][:10],
                     "note": c.cipher.decrypt_text(h["public_note_enc"])} for h in history],  # fmt: skip
        "notice": NOT_A_COMPLAINT,
    }


@router.get("/reports/aggregate")
def aggregate(c: AppContext = Depends(ctx)):
    """Conteos agregados por estado y categoría. Celdas con menos de k registros se suprimen."""
    k = c.settings.k_anonymity
    with c.db.connect() as conn:
        rows = conn.execute("SELECT state_code, category, COUNT(*) n FROM reports GROUP BY state_code, category").fetchall()
        total = conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0]
    by_state: dict[str, int] = {}
    cells = []
    for r in rows:
        by_state[r["state_code"]] = by_state.get(r["state_code"], 0) + r["n"]
        if r["n"] >= k:
            cells.append({"state_code": r["state_code"], "category": r["category"], "count": r["n"]})
    return {
        "total": total if total >= k else None,
        "by_state": {s: (n if n >= k else None) for s, n in by_state.items()},
        "cells": cells,
        "k_anonymity": k,
        "note": f"Registros ciudadanos NO verificados. Cifras menores a {k} se ocultan para proteger a quien reporta.",
    }


# --- moderación (requiere sesión) ---------------------------------------------------------------


def _report_out(c: AppContext, conn: sqlite3.Connection, row: sqlite3.Row, full: bool) -> dict:
    out = {
        "id": row["id"],
        "public_ref": row["public_ref"],
        "state_code": row["state_code"],
        "state_name": STATES[row["state_code"]]["name"],
        "incident_date": row["incident_date"],
        "category": row["category"],
        "category_label": REPORT_CATEGORIES[row["category"]],
        "suggested_category": row["suggested_category"],
        "urgency": row["urgency"],
        "victims_at_risk": bool(row["victims_at_risk"]),
        "status": row["status"],
        "status_label": REPORT_STATUS[row["status"]],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    if full:
        out["municipality"] = c.cipher.decrypt_text(row["municipality_enc"])
        out["locality"] = c.cipher.decrypt_text(row["locality_enc"])
        out["description"] = c.cipher.decrypt_text(row["description_enc"])
        out["history"] = [
            {"status": h["status"], "status_label": REPORT_STATUS[h["status"]], "at": h["at"], "actor_id": h["actor_id"],
             "public_note": c.cipher.decrypt_text(h["public_note_enc"]),
             "internal_note": c.cipher.decrypt_text(h["internal_note_enc"])}
            for h in conn.execute("SELECT * FROM report_history WHERE report_id = ? ORDER BY id", (row["id"],))
        ]  # fmt: skip
        out["evidence"] = [
            {"id": e["id"], "kind": e["kind"], "mime": e["mime"], "size": e["size"], "sha256": e["sha256"],
             "metadata_stripped": bool(e["metadata_stripped"])}
            for e in conn.execute("SELECT * FROM evidence WHERE report_id = ? ORDER BY id", (row["id"],))
        ]  # fmt: skip
        out["allowed_transitions"] = sorted(STATUS_TRANSITIONS[row["status"]])
    return out


@router.get("/staff/reports")
def list_reports(status_filter: str | None = None, c: AppContext = Depends(ctx), user=Depends(require_roles("moderador"))):
    if status_filter and status_filter not in REPORT_STATUS:
        raise HTTPException(422, "Estado no válido")
    sql = "SELECT * FROM reports"
    params: tuple = ()
    if status_filter:
        sql += " WHERE status = ?"
        params = (status_filter,)
    sql += (" ORDER BY (urgency = 'critica') DESC, victims_at_risk DESC, (urgency = 'alta') DESC,"
            " created_at DESC, id DESC LIMIT 500")
    with c.db.connect() as conn:
        rows = conn.execute(sql, params).fetchall()
        return {"items": [_report_out(c, conn, r, full=False) for r in rows]}


@router.get("/staff/reports/{report_id}")
def get_report(report_id: int, c: AppContext = Depends(ctx), user=Depends(require_roles("moderador"))):
    with c.db.transaction() as conn:
        row = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "No encontrado")
        audit(conn, user["id"], "report.viewed", "report", report_id)
        return _report_out(c, conn, row, full=True)


class StatusChange(BaseModel):
    status: str
    public_note: str | None = Field(default=None, max_length=1000)
    internal_note: str | None = Field(default=None, max_length=4000)


@router.post("/staff/reports/{report_id}/status")
def change_status(report_id: int, body: StatusChange, c: AppContext = Depends(ctx),
                  user=Depends(require_roles("moderador"))):  # fmt: skip
    if body.status not in REPORT_STATUS:
        raise HTTPException(422, "Estado no válido")
    if body.status == "canalizada" and not (body.internal_note and body.internal_note.strip()):
        raise HTTPException(422, "Indique en la nota interna a qué autoridad se canalizó y por qué medio")
    now = iso(utcnow())
    with c.db.transaction() as conn:
        row = conn.execute("SELECT status FROM reports WHERE id = ?", (report_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "No encontrado")
        if body.status not in STATUS_TRANSITIONS[row["status"]]:
            raise HTTPException(
                409, f"No se puede pasar de «{REPORT_STATUS[row['status']]}» a «{REPORT_STATUS[body.status]}»"
            )
        conn.execute(
            "UPDATE reports SET status = ?, updated_at = ?, closed_at = ? WHERE id = ?",
            (body.status, now, now if body.status == "cerrada" else None, report_id),
        )
        conn.execute(
            "INSERT INTO report_history(report_id, status, public_note_enc, internal_note_enc, actor_id, at)"
            " VALUES (?,?,?,?,?,?)",
            (report_id, body.status, c.cipher.encrypt_text(clean_text(body.public_note or "")),
             c.cipher.encrypt_text(clean_text(body.internal_note or "")), user["id"], now),
        )  # fmt: skip
        audit(conn, user["id"], "report.status", "report", report_id, f"{row['status']}->{body.status}")
        updated = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
        return _report_out(c, conn, updated, full=True)


@router.get("/staff/reports/{report_id}/evidence/{evidence_id}")
def download_evidence(report_id: int, evidence_id: int, c: AppContext = Depends(ctx),
                      user=Depends(require_roles("moderador"))):  # fmt: skip
    with c.db.transaction() as conn:
        e = conn.execute("SELECT * FROM evidence WHERE id = ? AND report_id = ?", (evidence_id, report_id)).fetchone()
        if e is None:
            raise HTTPException(404, "No encontrado")
        audit(conn, user["id"], "evidence.downloaded", "evidence", evidence_id)
    data = read_evidence(c.settings.storage_dir, e["stored_name"], c.cipher)
    ext = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "application/pdf": "pdf",
           "video/mp4": "mp4", "video/quicktime": "mov", "video/webm": "webm"}[e["mime"]]  # fmt: skip
    return Response(
        data,
        media_type=e["mime"],
        headers={
            "Content-Disposition": f'attachment; filename="evidencia-{report_id}-{evidence_id}.{ext}"',
            "Cache-Control": "no-store",
        },
    )
