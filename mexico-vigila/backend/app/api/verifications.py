"""Verificador de declaraciones públicas.

Proceso obligatorio (se comprueba al publicar): 1) afirmación identificada, 2) fuente original,
3) documentos oficiales, 4) estadísticas comparadas, 5) periodo revisado, 6) contradicciones,
7) fuentes presentadas, 8) conclusión explicada. Las opiniones y promesas no se califican.
No existe campo de partido político: se evalúan afirmaciones, no afiliaciones.
"""

from __future__ import annotations

import json
import re
import secrets
import sqlite3
from dataclasses import asdict
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, HttpUrl, field_validator

from ..analysis import documents as dx
from ..analysis.guardrails import DISCLAIMER
from ..analysis.textutils import fold
from ..core.catalogs import CLAIM_KINDS, RATING_DEFINITIONS, RATINGS, SOURCE_TYPES, VENUE_TYPES
from ..core.context import AppContext
from ..core.security import audit, clean_text, iso, utcnow
from .deps import ctx, require_roles
from .documents import search_passages

router = APIRouter(prefix="/api", tags=["verificador"])

EDITABLE = ["claim", "speaker", "speaker_role", "claim_date", "venue_type", "original_source_url",
            "original_source_title", "claim_kind", "period_checked", "statistics_compared", "contradictions",
            "rating", "summary", "analysis"]  # fmt: skip


def _https(v: HttpUrl | None) -> HttpUrl | None:
    if v is not None and v.scheme != "https":
        raise ValueError("El enlace debe usar https")
    return v


class VerificationIn(BaseModel):
    claim: str = Field(min_length=10, max_length=1500)
    speaker: str = Field(min_length=2, max_length=200)
    speaker_role: str | None = Field(default=None, max_length=200)
    claim_date: date
    venue_type: str
    original_source_url: HttpUrl
    original_source_title: str = Field(min_length=3, max_length=300)
    claim_kind: str

    _u = field_validator("original_source_url")(_https)

    @field_validator("venue_type")
    @classmethod
    def _venue(cls, v: str) -> str:
        if v not in VENUE_TYPES:
            raise ValueError("Tipo de intervención no válido")
        return v

    @field_validator("claim_kind")
    @classmethod
    def _kind(cls, v: str) -> str:
        if v not in CLAIM_KINDS:
            raise ValueError("Tipo de afirmación no válido")
        return v


class VerificationUpdate(BaseModel):
    claim: str | None = Field(default=None, min_length=10, max_length=1500)
    speaker: str | None = Field(default=None, min_length=2, max_length=200)
    speaker_role: str | None = Field(default=None, max_length=200)
    claim_date: date | None = None
    venue_type: str | None = None
    original_source_url: HttpUrl | None = None
    original_source_title: str | None = Field(default=None, max_length=300)
    claim_kind: str | None = None
    period_checked: str | None = Field(default=None, max_length=1000)
    statistics_compared: str | None = Field(default=None, max_length=4000)
    contradictions: str | None = Field(default=None, max_length=4000)
    rating: str | None = None
    summary: str | None = Field(default=None, max_length=600)
    analysis: str | None = Field(default=None, max_length=20000)
    change_note: str | None = Field(default=None, max_length=500)

    _u = field_validator("original_source_url")(_https)

    @field_validator("rating")
    @classmethod
    def _rating(cls, v: str | None) -> str | None:
        if v is not None and v not in RATINGS:
            raise ValueError("Calificación no válida")
        return v

    @field_validator("venue_type")
    @classmethod
    def _venue(cls, v: str | None) -> str | None:
        if v is not None and v not in VENUE_TYPES:
            raise ValueError("Tipo de intervención no válido")
        return v

    @field_validator("claim_kind")
    @classmethod
    def _kind(cls, v: str | None) -> str | None:
        if v is not None and v not in CLAIM_KINDS:
            raise ValueError("Tipo de afirmación no válido")
        return v


class SourceIn(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    url: HttpUrl
    publisher: str = Field(min_length=2, max_length=200)
    source_type: str
    locator: str | None = Field(default=None, max_length=200, description="Página, cuadro o apartado")
    accessed_on: date
    excerpt: str | None = Field(default=None, max_length=2000)

    _u = field_validator("url")(_https)

    @field_validator("source_type")
    @classmethod
    def _st(cls, v: str) -> str:
        if v not in SOURCE_TYPES:
            raise ValueError("Tipo de fuente no válido")
        return v


def _slug(claim: str, claim_date: date) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", fold(claim))[:50].strip("-")
    return f"{claim_date.isoformat()}-{base}-{secrets.token_hex(2)}"


def _row(conn: sqlite3.Connection, vid: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM verifications WHERE id = ?", (vid,)).fetchone()
    if row is None:
        raise HTTPException(404, "Verificación no encontrada")
    return row


def _out(conn: sqlite3.Connection, row: sqlite3.Row, staff: bool = False) -> dict:
    sources = [dict(s) | {"source_type_label": SOURCE_TYPES[s["source_type"]]}
               for s in conn.execute("SELECT * FROM verification_sources WHERE verification_id = ? ORDER BY id",
                                     (row["id"],))]  # fmt: skip
    revisions = conn.execute(
        "SELECT id, at, snapshot FROM verification_revisions WHERE verification_id = ? ORDER BY id", (row["id"],)
    ).fetchall()
    data = {k: row[k] for k in row.keys() if k not in {"created_by"}}
    data["is_demo"] = bool(row["is_demo"])
    data["rating_label"] = RATINGS.get(row["rating"] or "", None)
    data["rating_definition"] = RATING_DEFINITIONS.get(row["rating"] or "", None)
    data["venue_label"] = VENUE_TYPES[row["venue_type"]]
    data["claim_kind_label"] = CLAIM_KINDS[row["claim_kind"]]
    data["sources"] = sources
    data["revisions"] = [{"at": r["at"], "note": json.loads(r["snapshot"]).get("_change_note")} for r in revisions]
    if staff:
        data["checklist"] = publication_checklist(row, sources)
    return data


def publication_checklist(row: sqlite3.Row | dict, sources: list[dict]) -> list[dict]:
    rating = row["rating"]
    needs_official = rating not in (None, "evidencia_insuficiente")
    official = [s for s in sources if s["source_type"] == "oficial"]
    checks = [
        ("1. Afirmación identificada y factual", row["claim_kind"] == "factual" and len(row["claim"] or "") >= 10,
         "Solo se califican afirmaciones factuales. Las opiniones y promesas no reciben calificación."),
        ("2. Fuente original de la afirmación", bool(row["original_source_url"] and row["original_source_title"]), ""),
        ("3. Documentos oficiales consultados", bool(official) or not needs_official,
         "Agregue al menos una fuente oficial (o califique como «Evidencia insuficiente»)."),
        ("4. Estadísticas comparadas", bool((row["statistics_compared"] or "").strip()) or not needs_official,
         "Describa qué cifras se compararon y de qué fuentes."),
        ("5. Periodo revisado", bool((row["period_checked"] or "").strip()),
         "Indique el periodo al que se refiere la afirmación y el de las fuentes."),
        ("6. Contradicciones revisadas", bool((row["contradictions"] or "").strip()),
         "Escriba las contradicciones encontradas o «Ninguna detectada»."),
        ("7. Fuentes presentadas", len(sources) >= 1, "Agregue las fuentes con su página o apartado."),
        ("8. Conclusión explicada", bool(rating) and len((row["summary"] or "").strip()) >= 30
         and len((row["analysis"] or "").strip()) >= 200,
         "Asigne calificación, resumen (≥30 caracteres) y análisis (≥200 caracteres)."),
    ]  # fmt: skip
    return [{"step": s, "ok": bool(ok), "hint": h} for s, ok, h in checks]


@router.get("/verifications")
def list_published(rating: str | None = None, q: str | None = None, c: AppContext = Depends(ctx)):
    sql, params = "SELECT * FROM verifications WHERE status = 'publicada'", []
    if not c.settings.demo_data:
        sql += " AND is_demo = 0"
    if rating:
        sql += " AND rating = ?"
        params.append(rating)
    sql += " ORDER BY claim_date DESC, id DESC LIMIT 200"
    with c.db.connect() as conn:
        items = [_out(conn, r) for r in conn.execute(sql, params)]
    if q:
        fq = fold(q)
        items = [i for i in items if fq in fold(i["claim"] + " " + i["speaker"] + " " + (i["summary"] or ""))]
    return {"items": items, "ratings": RATINGS, "definitions": RATING_DEFINITIONS}


@router.get("/verifications/{slug}")
def get_published(slug: str, c: AppContext = Depends(ctx)):
    with c.db.connect() as conn:
        row = conn.execute("SELECT * FROM verifications WHERE slug = ? AND status = 'publicada'", (slug,)).fetchone()
        if row is None:
            raise HTTPException(404, "Verificación no encontrada")
        return _out(conn, row)


# --- equipo editorial -------------------------------------------------------------------------


def _snapshot(conn: sqlite3.Connection, vid: int, actor: int, note: str | None) -> None:
    row = dict(_row(conn, vid))
    row["_change_note"] = note
    conn.execute("INSERT INTO verification_revisions(verification_id, snapshot, actor_id, at) VALUES (?,?,?,?)",
                 (vid, json.dumps(row, ensure_ascii=False, default=str), actor, iso(utcnow())))  # fmt: skip


@router.get("/staff/verifications")
def staff_list(c: AppContext = Depends(ctx), user=Depends(require_roles("editor"))):
    with c.db.connect() as conn:
        return {"items": [_out(conn, r, staff=True)
                          for r in conn.execute("SELECT * FROM verifications ORDER BY updated_at DESC LIMIT 500")]}  # fmt: skip


@router.get("/staff/verifications/{vid}")
def staff_get(vid: int, c: AppContext = Depends(ctx), user=Depends(require_roles("editor"))):
    with c.db.connect() as conn:
        return _out(conn, _row(conn, vid), staff=True)


@router.post("/staff/verifications", status_code=201)
def create(body: VerificationIn, c: AppContext = Depends(ctx), user=Depends(require_roles("editor"))):
    now = iso(utcnow())
    with c.db.transaction() as conn:
        cur = conn.execute(
            "INSERT INTO verifications(slug, claim, speaker, speaker_role, claim_date, venue_type, original_source_url,"
            " original_source_title, claim_kind, created_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (_slug(body.claim, body.claim_date), clean_text(body.claim), clean_text(body.speaker),
             clean_text(body.speaker_role or "") or None, body.claim_date.isoformat(), body.venue_type,
             str(body.original_source_url), clean_text(body.original_source_title), body.claim_kind, user["id"], now, now),
        )  # fmt: skip
        vid = cur.lastrowid
        _snapshot(conn, vid, user["id"], "Creación")
        audit(conn, user["id"], "verification.created", "verification", vid)
        return _out(conn, _row(conn, vid), staff=True)


@router.put("/staff/verifications/{vid}")
def update(vid: int, body: VerificationUpdate, c: AppContext = Depends(ctx), user=Depends(require_roles("editor"))):
    changes = body.model_dump(exclude_unset=True)
    note = changes.pop("change_note", None)
    if not changes:
        raise HTTPException(422, "Sin cambios")
    with c.db.transaction() as conn:
        row = _row(conn, vid)
        if row["status"] == "publicada" and not (note and note.strip()):
            raise HTTPException(422, "Las correcciones a una verificación publicada requieren una nota pública de cambio")
        values = {}
        for k, v in changes.items():
            if isinstance(v, str):
                v = clean_text(v)
            elif v is not None and not isinstance(v, (int, float)):
                v = str(v)
            values[k] = v
        sets = ", ".join(f"{k} = ?" for k in values if k in EDITABLE)  # nombres de columna de lista cerrada
        conn.execute(f"UPDATE verifications SET {sets}, updated_at = ? WHERE id = ?",  # noqa: S608
                     [values[k] for k in values if k in EDITABLE] + [iso(utcnow()), vid])  # fmt: skip
        updated = _row(conn, vid)
        if updated["status"] == "publicada" and updated["claim_kind"] != "factual":
            raise HTTPException(422, "Una verificación publicada no puede convertirse en opinión o promesa")
        _snapshot(conn, vid, user["id"], note or "Edición de borrador")
        audit(conn, user["id"], "verification.updated", "verification", vid)
        return _out(conn, updated, staff=True)


@router.post("/staff/verifications/{vid}/sources", status_code=201)
def add_source(vid: int, body: SourceIn, c: AppContext = Depends(ctx), user=Depends(require_roles("editor"))):
    with c.db.transaction() as conn:
        _row(conn, vid)
        conn.execute(
            "INSERT INTO verification_sources(verification_id, title, url, publisher, source_type, locator, accessed_on,"
            " excerpt) VALUES (?,?,?,?,?,?,?,?)",
            (vid, clean_text(body.title), str(body.url), clean_text(body.publisher), body.source_type,
             clean_text(body.locator or "") or None, body.accessed_on.isoformat(), clean_text(body.excerpt or "") or None),
        )  # fmt: skip
        audit(conn, user["id"], "verification.source_added", "verification", vid)
        return _out(conn, _row(conn, vid), staff=True)


@router.delete("/staff/verifications/{vid}/sources/{sid}")
def remove_source(vid: int, sid: int, c: AppContext = Depends(ctx), user=Depends(require_roles("editor"))):
    with c.db.transaction() as conn:
        row = _row(conn, vid)
        if row["status"] == "publicada":
            raise HTTPException(409, "No se eliminan fuentes de una verificación publicada; agregue una corrección")
        conn.execute("DELETE FROM verification_sources WHERE id = ? AND verification_id = ?", (sid, vid))
        audit(conn, user["id"], "verification.source_removed", "verification", vid)
        return _out(conn, _row(conn, vid), staff=True)


@router.post("/staff/verifications/{vid}/publish")
def publish(vid: int, c: AppContext = Depends(ctx), user=Depends(require_roles("editor"))):
    with c.db.transaction() as conn:
        row = _row(conn, vid)
        if row["claim_kind"] != "factual":
            raise HTTPException(422, "Las opiniones y promesas no se califican ni se publican como verificaciones")
        sources = [dict(s) for s in conn.execute("SELECT * FROM verification_sources WHERE verification_id = ?", (vid,))]
        checklist = publication_checklist(row, sources)
        missing = [c_["step"] + ": " + c_["hint"] for c_ in checklist if not c_["ok"]]
        if missing:
            raise HTTPException(422, {"message": "Faltan pasos del proceso de verificación", "missing": missing})
        now = iso(utcnow())
        conn.execute("UPDATE verifications SET status = 'publicada', published_at = COALESCE(published_at, ?),"
                     " updated_at = ? WHERE id = ?", (now, now, vid))  # fmt: skip
        _snapshot(conn, vid, user["id"], "Publicación")
        audit(conn, user["id"], "verification.published", "verification", vid)
        return _out(conn, _row(conn, vid), staff=True)


class AssistIn(BaseModel):
    claim: str = Field(min_length=10, max_length=1500)
    document_ids: list[int] | None = None


@router.post("/staff/verifications/assist")
def assist(body: AssistIn, c: AppContext = Depends(ctx), user=Depends(require_roles("editor"))):
    """Busca en los documentos importados pasajes y cifras relacionadas con la afirmación.
    Es un apoyo: la calificación la decide siempre una persona con base en las fuentes."""
    claim_figs = dx.figures_in_claim(body.claim)
    terms = dx.claim_terms(body.claim)
    with c.db.connect() as conn:
        passages = search_passages(conn, " ".join(terms), limit=15, doc_ids=body.document_ids)
        comparisons = []
        doc_ids = sorted({p["document_id"] for p in passages})
        for did in doc_ids:
            pages = [r[0] for r in conn.execute("SELECT text FROM document_pages WHERE document_id = ? ORDER BY page",
                                                (did,))]  # fmt: skip
            result = dx.compare_figures(claim_figs, dx.find_figures(pages))
            title = conn.execute("SELECT title FROM documents WHERE id = ?", (did,)).fetchone()[0]
            for kind in ("consistent", "possible_inconsistencies"):
                for pair in result[kind][:10]:
                    comparisons.append({"document_id": did, "title": title, "kind": kind, **pair})
    return {
        "claim_figures": [asdict(f) for f in claim_figs],
        "search_terms": terms,
        "passages": passages,
        "comparisons": comparisons,
        "disclaimer": DISCLAIMER + " Una coincidencia o diferencia numérica no basta para calificar: revise "
        "periodos, definiciones y el contexto completo.",
    }
