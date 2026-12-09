"""Inteligencia documental: importar, extraer, buscar, resumir, comparar y detectar faltantes."""

from __future__ import annotations

import hashlib
import re
import sqlite3
from dataclasses import asdict

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, HttpUrl

from ..analysis import documents as dx
from ..analysis.guardrails import DISCLAIMER
from ..core.catalogs import DOCUMENT_TYPES, SOURCE_TYPES
from ..core.context import AppContext
from ..core.security import audit, clean_text, iso, utcnow
from .deps import client_id, ctx, require_roles

router = APIRouter(prefix="/api", tags=["documentos"])

MAX_DOC_MB = 25


def analyze_pages(pages: list[str], doc_type: str | None = None) -> dict:
    classification = dx.classify_document(pages)
    effective_type = doc_type or classification["type"]
    figures = dx.find_figures(pages)
    return {
        "pages": len(pages),
        "characters": sum(len(p) for p in pages),
        "classification": classification,
        "summary": dx.summarize(pages),
        "dates": [asdict(d) for d in dx.find_dates(pages)][:200],
        "figures": [asdict(f) for f in figures][:300],
        "missing_information": dx.missing_information(pages, effective_type),
        "disclaimer": DISCLAIMER,
    }


async def _read_upload(file: UploadFile) -> bytes:
    data = await file.read(MAX_DOC_MB * 1024 * 1024 + 1)
    if len(data) > MAX_DOC_MB * 1024 * 1024:
        raise HTTPException(413, f"El documento supera {MAX_DOC_MB} MB")
    return data


@router.post("/documents/analyze")
async def analyze_without_storing(request: Request, file: UploadFile = File(...), c: AppContext = Depends(ctx)):
    """Análisis inmediato para cualquier persona. El archivo NO se guarda."""
    if not c.limiter.hit("analyze", client_id(request), 30, 3600):
        raise HTTPException(429, "Demasiadas solicitudes. Intente más tarde.")
    data = await _read_upload(file)
    try:
        pages = dx.extract_pages(data, file.filename or "")
    except dx.UnsupportedDocument as exc:
        raise HTTPException(422, str(exc)) from exc
    return analyze_pages(pages)


def _doc_out(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"], "title": row["title"], "publisher": row["publisher"], "source_type": row["source_type"],
        "source_type_label": SOURCE_TYPES[row["source_type"]], "doc_type": row["doc_type"],
        "doc_type_label": DOCUMENT_TYPES.get(row["doc_type"] or "otro"), "source_url": row["source_url"],
        "published_on": row["published_on"], "pages": row["pages"], "sha256": row["sha256"],
        "is_demo": bool(row["is_demo"]), "created_at": row["created_at"],
    }  # fmt: skip


def store_document(c: AppContext, conn: sqlite3.Connection, *, data: bytes, filename: str, title: str, publisher: str,
                   source_type: str, source_url: str | None, published_on: str | None, doc_type: str | None,
                   actor_id: int | None, is_demo: bool = False) -> int:  # fmt: skip
    pages = dx.extract_pages(data, filename)
    digest = hashlib.sha256(data).hexdigest()
    if conn.execute("SELECT 1 FROM documents WHERE sha256 = ?", (digest,)).fetchone():
        raise HTTPException(409, "Este documento ya fue importado")
    doc_type = doc_type or dx.classify_document(pages)["type"]
    cur = conn.execute(
        "INSERT INTO documents(title, publisher, source_type, doc_type, source_url, published_on, sha256, pages,"
        " is_demo, created_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (title, publisher, source_type, doc_type, source_url, published_on, digest, len(pages), int(is_demo), actor_id,
         iso(utcnow())),
    )  # fmt: skip
    doc_id = cur.lastrowid
    for n, text in enumerate(pages, start=1):
        conn.execute("INSERT INTO document_pages(document_id, page, text) VALUES (?,?,?)", (doc_id, n, text))
        conn.execute("INSERT INTO document_fts(text, document_id, page) VALUES (?,?,?)", (text, doc_id, n))
    return doc_id


@router.post("/staff/documents", status_code=201)
async def import_document(
    file: UploadFile = File(...),
    title: str = Form(..., min_length=3, max_length=300),
    publisher: str = Form(..., min_length=2, max_length=200),
    source_type: str = Form(...),
    source_url: str | None = Form(None),
    published_on: str | None = Form(None),
    doc_type: str | None = Form(None),
    c: AppContext = Depends(ctx),
    user=Depends(require_roles("editor")),
):
    if source_type not in SOURCE_TYPES:
        raise HTTPException(422, "Tipo de fuente no válido")
    if doc_type and doc_type not in DOCUMENT_TYPES:
        raise HTTPException(422, "Tipo de documento no válido")
    if source_url:
        try:
            url = HttpUrl(source_url)
        except Exception as exc:
            raise HTTPException(422, "URL de la fuente no válida") from exc
        if url.scheme != "https":
            raise HTTPException(422, "La URL de la fuente debe ser https")
    if published_on and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", published_on):
        raise HTTPException(422, "Fecha de publicación con formato AAAA-MM-DD")
    data = await _read_upload(file)
    try:
        with c.db.transaction() as conn:
            doc_id = store_document(c, conn, data=data, filename=file.filename or "", title=clean_text(title),
                                    publisher=clean_text(publisher), source_type=source_type, source_url=source_url,
                                    published_on=published_on, doc_type=doc_type, actor_id=user["id"])  # fmt: skip
            audit(conn, user["id"], "document.imported", "document", doc_id)
    except dx.UnsupportedDocument as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"id": doc_id}


@router.get("/documents")
def list_documents(c: AppContext = Depends(ctx)):
    where = "" if c.settings.demo_data else " WHERE is_demo = 0"
    sql = "SELECT * FROM documents" + where + " ORDER BY id DESC"  # noqa: S608 (texto fijo)
    with c.db.connect() as conn:
        return {"items": [_doc_out(r) for r in conn.execute(sql)]}


def _pages(conn: sqlite3.Connection, doc_id: int) -> list[str]:
    return [r[0] for r in conn.execute("SELECT text FROM document_pages WHERE document_id = ? ORDER BY page", (doc_id,))]


def _get_doc(conn: sqlite3.Connection, doc_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Documento no encontrado")
    return row


@router.get("/documents/{doc_id}")
def get_document(doc_id: int, c: AppContext = Depends(ctx)):
    with c.db.connect() as conn:
        row = _get_doc(conn, doc_id)
        pages = _pages(conn, doc_id)
    return _doc_out(row) | {"analysis": analyze_pages(pages, row["doc_type"])}


@router.get("/documents/{doc_id}/pages/{page}")
def get_page(doc_id: int, page: int, c: AppContext = Depends(ctx)):
    with c.db.connect() as conn:
        _get_doc(conn, doc_id)
        row = conn.execute("SELECT text FROM document_pages WHERE document_id = ? AND page = ?", (doc_id, page)).fetchone()
    if row is None:
        raise HTTPException(404, "Página no encontrada")
    return {"document_id": doc_id, "page": page, "text": row[0]}


def fts_query(q: str) -> str:
    """Convierte texto libre en una consulta FTS5 segura (cada término entre comillas)."""
    terms = re.findall(r"[\wáéíóúüñÁÉÍÓÚÜÑ]+", q)[:12]
    return " ".join('"' + t.replace('"', "") + '"' for t in terms)


def search_passages(conn: sqlite3.Connection, q: str, limit: int = 20, doc_ids: list[int] | None = None) -> list[dict]:
    query = fts_query(q)
    if not query:
        return []
    sql = ("SELECT document_id, page, snippet(document_fts, 0, '«', '»', '…', 24) AS snip, bm25(document_fts) AS score "
           "FROM document_fts WHERE document_fts MATCH ?")  # fmt: skip
    params: list = [query]
    if doc_ids:
        sql += f" AND document_id IN ({','.join('?' * len(doc_ids))})"  # noqa: S608 (solo marcadores ?)
        params += doc_ids
    sql += " ORDER BY score LIMIT ?"
    params.append(limit)
    out = []
    for r in conn.execute(sql, params):
        d = conn.execute("SELECT title, publisher, source_type, source_url FROM documents WHERE id = ?",
                         (r["document_id"],)).fetchone()  # fmt: skip
        out.append({"document_id": r["document_id"], "page": r["page"], "snippet": r["snip"], "title": d["title"],
                    "publisher": d["publisher"], "source_type": d["source_type"], "source_url": d["source_url"]})  # fmt: skip
    return out


@router.get("/documents-search")
def search(q: str, c: AppContext = Depends(ctx)):
    if len(q) > 200:
        raise HTTPException(422, "Consulta demasiado larga")
    with c.db.connect() as conn:
        return {"query": q, "results": search_passages(conn, q, limit=30)}


class CompareIn(BaseModel):
    a: int
    b: int


@router.post("/documents/compare")
def compare(body: CompareIn, c: AppContext = Depends(ctx)):
    with c.db.connect() as conn:
        da, db_ = _get_doc(conn, body.a), _get_doc(conn, body.b)
        pa, pb = _pages(conn, body.a), _pages(conn, body.b)
    result = dx.compare_figures(dx.find_figures(pa), dx.find_figures(pb))
    return {"a": _doc_out(da), "b": _doc_out(db_), **result}
