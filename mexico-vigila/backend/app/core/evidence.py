"""Evidencias: validación por contenido real (no por extensión), limpieza de metadatos y cifrado.

- Imágenes: se vuelven a codificar con Pillow, lo que elimina EXIF/GPS (ubicación) y otros metadatos.
- PDF: se reescribe sin metadatos del documento (autor, software, fechas) con pypdf.
- Video: NO se pueden limpiar sin herramientas adicionales (ffmpeg). Se acepta, se marca
  metadata_stripped = 0 y la interfaz advierte a la persona ANTES de adjuntarlo.
Todo archivo se guarda cifrado con un nombre aleatorio; el nombre original no se conserva.
"""

from __future__ import annotations

import hashlib
import io
import os
import secrets
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, UnidentifiedImageError
from pypdf import PdfReader, PdfWriter

from .crypto import Cipher

Image.MAX_IMAGE_PIXELS = 60_000_000  # protección contra "bombas de descompresión"


class EvidenceRejected(ValueError):
    pass


@dataclass
class StoredEvidence:
    stored_name: str
    kind: str
    mime: str
    size: int
    sha256: str
    metadata_stripped: bool


def sniff(data: bytes) -> tuple[str, str] | None:
    """Identifica el tipo por sus 'números mágicos'. Devuelve (tipo, mime) o None."""
    if data.startswith(b"\xff\xd8\xff"):
        return "imagen", "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "imagen", "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "imagen", "image/webp"
    if data.startswith(b"%PDF-"):
        return "documento", "application/pdf"
    if data[4:8] == b"ftyp":
        brand = data[8:12]
        if brand in {b"qt  "}:
            return "video", "video/quicktime"
        if brand[:3] in {b"iso", b"mp4", b"avc", b"M4V", b"mp7", b"dash"} or brand[:2] == b"3g":
            return "video", "video/mp4"
        if brand in {b"heic", b"heix", b"mif1", b"msf1"}:
            return None  # HEIC: no se puede limpiar con certeza; se pide convertir a JPG
    if data.startswith(b"\x1a\x45\xdf\xa3"):
        return "video", "video/webm"
    return None


def _clean_image(data: bytes, mime: str) -> bytes:
    try:
        with Image.open(io.BytesIO(data)) as img:
            img.load()
            fmt = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}[mime]
            # Copia solo los píxeles: ningún bloque de metadatos (EXIF, GPS, XMP, texto PNG) sobrevive.
            clean = Image.frombytes(img.mode, img.size, img.tobytes())
            if img.mode == "P" and img.getpalette():
                clean.putpalette(img.getpalette())
            if fmt == "JPEG" and clean.mode not in ("RGB", "L"):
                clean = clean.convert("RGB")
            out = io.BytesIO()
            if fmt == "PNG":
                clean.save(out, format=fmt)
            else:
                clean.save(out, format=fmt, quality=90)
            return out.getvalue()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise EvidenceRejected("La imagen está dañada o no es válida.") from exc


def _clean_pdf(data: bytes) -> bytes:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise EvidenceRejected("El PDF está protegido con contraseña.")
        writer = PdfWriter()
        for page in reader.pages:
            writer.add_page(page)
        writer.add_metadata({"/Producer": "", "/Creator": "", "/Author": "", "/Title": ""})
        out = io.BytesIO()
        writer.write(out)
        return out.getvalue()
    except EvidenceRejected:
        raise
    except Exception as exc:
        raise EvidenceRejected("El PDF está dañado o no es válido.") from exc


def process_and_store(data: bytes, storage_dir: Path, cipher: Cipher, max_bytes: int) -> StoredEvidence:
    if not data:
        raise EvidenceRejected("El archivo está vacío.")
    if len(data) > max_bytes:
        raise EvidenceRejected(f"El archivo supera el máximo de {max_bytes // (1024 * 1024)} MB.")
    detected = sniff(data)
    if detected is None:
        raise EvidenceRejected("Tipo de archivo no permitido. Se aceptan JPG, PNG, WEBP, PDF, MP4, MOV y WEBM.")
    kind, mime = detected
    stripped = False
    if kind == "imagen":
        data, stripped = _clean_image(data, mime), True
    elif kind == "documento":
        data, stripped = _clean_pdf(data), True
    digest = hashlib.sha256(data).hexdigest()
    storage_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(storage_dir, 0o700)
    stored_name = secrets.token_hex(16) + ".bin"
    path = storage_dir / stored_name
    path.write_bytes(cipher.encrypt_bytes(data))
    os.chmod(path, 0o600)
    return StoredEvidence(stored_name, kind, mime, len(data), digest, stripped)


def read_evidence(storage_dir: Path, stored_name: str, cipher: Cipher) -> bytes:
    if "/" in stored_name or "\\" in stored_name or ".." in stored_name:
        raise EvidenceRejected("Nombre inválido")
    return cipher.decrypt_bytes((storage_dir / stored_name).read_bytes())


def secure_delete(storage_dir: Path, stored_name: str) -> None:
    """Sobrescribe y elimina. (En SSD/journaling la sobrescritura no es garantía física; el cifrado sí.)"""
    path = storage_dir / stored_name
    if path.exists():
        size = path.stat().st_size
        with open(path, "r+b") as fh:
            fh.write(secrets.token_bytes(size))
            fh.flush()
            os.fsync(fh.fileno())
        path.unlink()
