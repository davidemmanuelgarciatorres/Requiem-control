"""Laboratorio de conocimiento: documentos, notas, etiquetas, relaciones y búsqueda en su texto."""

import csv
import hashlib
import io
import json
import re
import shutil
import subprocess
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from typing import ClassVar

from defusedxml import ElementTree
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from booths import clock
from booths.db import DB, Row, dumps, new_id
from booths.engines.search import Vectors, fts, fuse

MAX_TEXT = 2_000_000
MAX_UNZIPPED = 60_000_000
CHUNK = 1200
TEXT_TYPES = {".txt", ".md", ".log", ".json", ".xml", ".yaml", ".yml", ".py", ".js", ".kt", ".html", ".htm", ".csv"}
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


class ExtractError(Exception):
    pass


class _HTMLText(HTMLParser):
    SKIP: ClassVar = {"script", "style", "noscript", "svg", "nav", "footer", "form", "iframe", "template"}
    BLOCK: ClassVar = {"p", "div", "li", "br", "tr", "h1", "h2", "h3", "h4", "section", "article", "blockquote", "pre"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.title = ""
        self._skip = 0
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self.SKIP:
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self.SKIP:
            self._skip = max(0, self._skip - 1)
        elif tag == "title":
            self._in_title = False
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        elif not self._skip:
            self.out.append(data)


def tidy(text: str) -> str:
    text = re.sub(r"[ \t\r\f\v\xa0]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", re.sub(r" *\n *", "\n", text)).strip()


def html_text(html: str) -> tuple[str, str]:
    p = _HTMLText()
    p.feed(html)
    p.close()
    return " ".join(p.title.split()), tidy("".join(p.out))


def tesseract() -> str | None:
    return shutil.which("tesseract")


def tesseract_langs() -> list[str]:
    exe = tesseract()
    if not exe:
        return []
    r = subprocess.run([exe, "--list-langs"], capture_output=True, text=True, timeout=20, check=False)  # noqa: S603
    return [line.strip() for line in r.stdout.splitlines()[1:] if line.strip()]


def ocr(path: Path) -> str:
    """OCR local con Tesseract. Gratis y sin enviar la imagen a ningún sitio."""
    exe = tesseract()
    if not exe:
        raise ExtractError("OCR local no disponible: instala Tesseract (apt install tesseract-ocr tesseract-ocr-spa).")
    langs = [lang for lang in ("spa", "eng") if lang in tesseract_langs()]
    cmd = [exe, str(path), "stdout", *(["-l", "+".join(langs)] if langs else [])]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=90, check=False)  # noqa: S603
    except subprocess.TimeoutExpired as e:
        raise ExtractError("El OCR tardó demasiado.") from e
    if r.returncode != 0:
        raise ExtractError("El OCR no pudo leer la imagen.")
    return tidy(r.stdout.decode(errors="replace"))


def _pdf(data: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ExtractError("El PDF está protegido con contraseña.")
        text = tidy("\n\n".join(page.extract_text() or "" for page in reader.pages))
    except (PyPdfError, ValueError, KeyError, RecursionError) as e:
        raise ExtractError("El PDF está dañado o no se puede leer.") from e
    if len(text) < 20:
        raise ExtractError("El PDF no contiene texto (parece escaneado). Sube las páginas como imagen para usar OCR.")
    return text


def _docx(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            info = z.getinfo("word/document.xml")
            if info.file_size > MAX_UNZIPPED:
                raise ExtractError("El documento es demasiado grande.")
            root = ElementTree.fromstring(z.read(info))
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as e:
        raise ExtractError("El archivo .docx está dañado.") from e
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    paragraphs = []
    for p in root.iter(f"{ns}p"):
        paragraphs.append("".join(t.text or "" if t.tag == f"{ns}t" else "\t" if t.tag == f"{ns}tab" else ""
                                  for t in p.iter()))  # fmt: skip
    return tidy("\n".join(paragraphs))


def extract(name: str, data: bytes, path: Path) -> str:
    """Texto de un archivo, o ExtractError explicando por qué no. Nunca devuelve texto vacío como si fuera un éxito."""
    ext = Path(name).suffix.lower()
    if ext == ".pdf":
        text = _pdf(data)
    elif ext == ".docx":
        text = _docx(data)
    elif ext in IMAGE_TYPES:
        text = ocr(path)
    elif ext in TEXT_TYPES:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("latin-1")
        if "\x00" in text:
            raise ExtractError("El archivo no es de texto.")
        if ext in (".html", ".htm"):
            text = html_text(text)[1]
        elif ext == ".csv":
            text = "\n".join(" | ".join(row) for row in csv.reader(io.StringIO(text)))
    else:
        raise ExtractError(f"Formato no compatible: {ext or 'sin extensión'}. Admite PDF, DOCX, texto, CSV e imágenes.")
    if not text.strip():
        raise ExtractError("No se encontró texto en el archivo.")
    if len(text) > MAX_TEXT:
        raise ExtractError(f"El texto es demasiado largo ({len(text):,} caracteres; máximo {MAX_TEXT:,}).")
    return text


def split(text: str) -> list[str]:
    """Trozos de ~1200 caracteres que respetan párrafos cuando se puede."""
    chunks, current = [], ""
    for para in re.split(r"\n\s*\n", text):
        while len(para) > CHUNK:
            cut = max(para.rfind(". ", 0, CHUNK), para.rfind(" ", 0, CHUNK))
            cut = cut + 1 if cut > CHUNK // 2 else CHUNK
            if current:
                chunks.append(current)
                current = ""
            chunks.append(para[:cut].strip())
            para = para[cut:]
        if len(current) + len(para) > CHUNK and current:
            chunks.append(current)
            current = ""
        current = f"{current}\n\n{para}".strip()
    return [*chunks, current] if current else chunks


class Knowledge:
    COLS = "id, title, kind, mime, status, error, tags, project_id, length(text) AS chars, created_at, updated_at"

    def __init__(self, db: DB, vectors: Vectors, files: Path) -> None:
        self.db = db
        self.vectors = vectors
        self.files = files
        files.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _out(row: Row) -> Row:
        return {**row, "tags": json.loads(row["tags"])}

    def all(self, tag: str | None = None, project_id: str | None = None) -> list[Row]:
        rows = [self._out(r) for r in self.db.all(f"SELECT {self.COLS} FROM documents ORDER BY updated_at DESC")]
        return [
            r for r in rows
            if (not tag or tag in r["tags"]) and (not project_id or r["project_id"] == project_id)
        ]  # fmt: skip

    def get(self, id_: str) -> Row | None:
        row = self.db.one(f"SELECT {self.COLS}, text FROM documents WHERE id=?", id_)
        if not row:
            return None
        links = self.db.all(
            "SELECT d.id, d.title, l.label FROM doc_links l JOIN documents d "
            "ON d.id = CASE WHEN l.a=? THEN l.b ELSE l.a END WHERE l.a=? OR l.b=?", id_, id_, id_,
        )  # fmt: skip
        return {**self._out(row), "links": links}

    def _index(self, id_: str, text: str) -> None:
        for c in self.db.all("SELECT id FROM chunks WHERE document_id=?", id_):
            self.db.run("DELETE FROM chunks_fts WHERE ref=?", c["id"])
            self.db.run("DELETE FROM vectors WHERE ref=?", "c:" + c["id"])
        self.db.run("DELETE FROM chunks WHERE document_id=?", id_)
        for i, part in enumerate(split(text)):
            cid = new_id()
            self.db.insert("chunks", {"id": cid, "document_id": id_, "seq": i, "text": part})
            self.db.insert("chunks_fts", {"ref": cid, "body": part})

    def add_note(
        self, title: str, text: str, tags: list[str], project_id: str | None = None, kind: str = "nota"
    ) -> Row:
        id_, t = new_id(), clock.iso()
        with self.db.tx():
            self.db.insert("documents", {
                "id": id_, "title": title, "kind": kind, "mime": "text/markdown", "status": "procesado",
                "error": None, "text": text, "tags": dumps(tags), "project_id": project_id,
                "sha256": hashlib.sha256(text.encode()).hexdigest(), "file": None, "created_at": t, "updated_at": t,
            })  # fmt: skip
            self._index(id_, text)
        doc = self.get(id_)
        assert doc
        return doc

    def add_file(self, name: str, mime: str, data: bytes, tags: list[str], project_id: str | None = None) -> Row:
        """Guarda el original y procesa su texto. Si no se puede leer, queda como «error» con el motivo."""
        sha = hashlib.sha256(data).hexdigest()
        dup = self.db.one("SELECT id FROM documents WHERE sha256=? AND status='procesado' AND file IS NOT NULL", sha)
        if dup and (doc := self.get(dup["id"])):
            return {**doc, "duplicate": True}
        id_, t = new_id(), clock.iso()
        path = self.files / (id_ + (Path(name).suffix.lower()[:10] if Path(name).suffix[1:].isalnum() else ""))
        path.write_bytes(data)
        try:
            text, status, error = extract(name, data, path), "procesado", None
        except ExtractError as e:
            text, status, error = "", "error", str(e)
        with self.db.tx():
            self.db.insert("documents", {
                "id": id_, "title": Path(name).name[:200], "kind": "archivo", "mime": mime, "status": status,
                "error": error, "text": text, "tags": dumps(tags), "project_id": project_id, "sha256": sha,
                "file": path.name, "created_at": t, "updated_at": t,
            })  # fmt: skip
            if text:
                self._index(id_, text)
        doc = self.get(id_)
        assert doc
        return doc

    def update(
        self, id_: str, *, title: str | None = None, text: str | None = None, tags: list[str] | None = None,
        project_id: str | None = None,
    ) -> Row:  # fmt: skip
        doc = self.get(id_)
        if not doc:
            raise KeyError(id_)
        if text is not None and doc["kind"] == "archivo":
            raise ValueError("El texto de un archivo no se edita; crea una nota aparte.")
        changes: Row = {"updated_at": clock.iso()}
        if title:
            changes["title"] = title
        if tags is not None:
            changes["tags"] = dumps(tags)
        if project_id is not None:
            changes["project_id"] = project_id or None
        with self.db.tx():
            if text is not None:
                changes["text"] = text
                changes["sha256"] = hashlib.sha256(text.encode()).hexdigest()
                self._index(id_, text)
            self.db.update("documents", id_, changes)
        return self.get(id_) or {}

    def link(self, a: str, b: str, label: str) -> None:
        if a == b:
            raise ValueError("Un documento no se relaciona consigo mismo.")
        if not self.get(a) or not self.get(b):
            raise KeyError("documento")
        first, second = sorted((a, b))
        self.db.run("INSERT OR REPLACE INTO doc_links(a, b, label) VALUES(?,?,?)", first, second, label)

    def delete(self, id_: str) -> bool:
        row = self.db.one("SELECT file FROM documents WHERE id=?", id_)
        if not row:
            return False
        with self.db.tx():
            self._index(id_, "")
            self.db.run("DELETE FROM documents WHERE id=?", id_)
        if row["file"]:
            (self.files / row["file"]).unlink(missing_ok=True)
        return True

    async def search(self, query: str, limit: int = 6) -> list[Row]:
        ids = fuse(
            [fts(self.db, "chunks_fts", query, limit * 3), await self.vectors.rank("c:", query, limit * 2)], limit
        )
        out = []
        for cid in ids:
            r = self.db.one(
                "SELECT d.id AS document_id, d.title, c.seq AS fragment, c.text FROM chunks c "
                "JOIN documents d ON d.id=c.document_id WHERE c.id=?", cid,
            )  # fmt: skip
            if r:
                out.append(r)
        return out
