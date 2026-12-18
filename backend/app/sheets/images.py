"""Imágenes del libro (Insertar → Imagen, Imagen en celda, imágenes de un archivo importado).

El servidor no confía en lo que llega: revisa con Pillow que sea una imagen real de un formato permitido, limita los
píxeles (una «bomba de descompresión» no pasa), corrige la orientación de la cámara y la vuelve a codificar sin
metadatos (EXIF, GPS, perfiles). PNG, GIF y BMP quedan como PNG (sin pérdida, con transparencia), JPEG como JPEG y
WebP como PNG (Excel no abre WebP). La misma imagen subida dos veces en un libro se guarda una sola vez.
"""

import hashlib
import io
import uuid
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import Workbook, WorkbookImage

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_IMPORT_BYTES = 20 * 1024 * 1024  # una imagen dentro de un archivo importado (se reduce al guardarla)
MAX_SOURCE_PIXELS = 40_000_000
MAX_SIDE = 4096
MAX_IMAGES = 300  # por libro
MAX_TOTAL_BYTES = 60 * 1024 * 1024  # por libro
ALLOWED = {"PNG", "JPEG", "GIF", "WEBP", "BMP"}
MIMES = {"PNG": "image/png", "JPEG": "image/jpeg"}


def _error(code: str, message: str, status: int = 422) -> ApiError:
    return ApiError(status, code, message)


@dataclass
class Processed:
    data: bytes
    mime: str
    width: int
    height: int


def process(raw: bytes, max_bytes: int = MAX_UPLOAD_BYTES) -> Processed:
    """Revisa y vuelve a codificar la imagen. Errores: `sheet.image_*` con un mensaje para la persona."""
    if not raw:
        raise _error("sheet.image_empty", "La imagen está vacía.")
    if len(raw) > max_bytes:
        raise _error("sheet.image_too_large", "La imagen pesa más de 5 MB.", 413)
    try:
        with Image.open(io.BytesIO(raw)) as probe:
            fmt = probe.format
            w, h = probe.size
            probe.verify()
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as e:
        raise _error("sheet.image_invalid", "El archivo no es una imagen válida.") from e
    if fmt not in ALLOWED:
        raise _error("sheet.image_format", "Formato no admitido. Usa PNG, JPG, GIF, WebP o BMP.")
    if w * h > MAX_SOURCE_PIXELS:
        raise _error("sheet.image_pixels", "La imagen tiene demasiados píxeles.")
    try:
        with Image.open(io.BytesIO(raw)) as source:
            source.seek(0)  # un GIF animado queda con su primer cuadro
            img: Image.Image = ImageOps.exif_transpose(source)
            img.load()
    except (OSError, ValueError, Image.DecompressionBombError) as e:
        raise _error("sheet.image_invalid", "El archivo no es una imagen válida.") from e
    img.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    if fmt == "JPEG":
        img.convert("RGB").save(out, format="JPEG", quality=90, optimize=True)
        target = "JPEG"
    else:
        keep = "RGBA" if img.mode in ("RGBA", "LA", "P", "PA") else "RGB"
        img.convert(keep).save(out, format="PNG", optimize=True)
        target = "PNG"
    # Sin `exif`/`icc_profile` al guardar: los metadatos de la foto original no se conservan.
    return Processed(out.getvalue(), MIMES[target], img.width, img.height)


def store(
    db: Session, wb: Workbook, raw: bytes, user_id: uuid.UUID | None, max_bytes: int = MAX_UPLOAD_BYTES
) -> WorkbookImage:
    """Guarda la imagen en el libro (o devuelve la que ya estaba igual), dentro de los límites del libro."""
    img = process(raw, max_bytes)
    digest = hashlib.sha256(img.data).hexdigest()
    same = db.scalar(select(WorkbookImage).where(WorkbookImage.workbook_id == wb.id, WorkbookImage.sha256 == digest))
    if same is not None:
        return same
    count, total = db.execute(
        select(func.count(), func.coalesce(func.sum(WorkbookImage.size), 0)).where(WorkbookImage.workbook_id == wb.id)
    ).one()
    if count >= MAX_IMAGES:
        raise _error("sheet.image_limit", f"El libro ya tiene {MAX_IMAGES} imágenes.")
    if total + len(img.data) > MAX_TOTAL_BYTES:
        raise _error("sheet.image_space", "Las imágenes del libro ya ocupan el espacio permitido (60 MB).")
    row = WorkbookImage(
        workbook_id=wb.id,
        id=uuid.uuid4(),
        organization_id=wb.organization_id,
        mime=img.mime,
        width=img.width,
        height=img.height,
        size=len(img.data),
        sha256=digest,
        data=img.data,
        created_by=user_id,
    )
    db.add(row)
    db.flush()
    return row


def get(db: Session, wb: Workbook, image_id: uuid.UUID) -> WorkbookImage | None:
    return db.get(WorkbookImage, (wb.id, image_id))


def existing(db: Session, wb: Workbook, ids: set[str]) -> set[str]:
    """Cuáles de estos identificadores son imágenes de este libro."""
    valid: list[uuid.UUID] = []
    for x in ids:
        try:
            valid.append(uuid.UUID(x))
        except ValueError:
            continue
    if not valid:
        return set()
    rows = db.scalars(
        select(WorkbookImage.id).where(WorkbookImage.workbook_id == wb.id, WorkbookImage.id.in_(valid))
    ).all()
    return {str(x) for x in rows}


def data_of(db: Session, wb: Workbook, ids: set[str]) -> dict[str, bytes]:
    """Los bytes de esas imágenes del libro (para exportarlo), por identificador."""
    valid = existing(db, wb, ids)
    if not valid:
        return {}
    rows = db.execute(
        select(WorkbookImage.id, WorkbookImage.data).where(
            WorkbookImage.workbook_id == wb.id, WorkbookImage.id.in_([uuid.UUID(x) for x in valid])
        )
    ).all()
    return {str(i): bytes(d) for i, d in rows}


def copy_all(db: Session, source: Workbook, target: Workbook) -> None:
    """Al duplicar el libro: las mismas imágenes con los mismos identificadores (los objetos copiados las usan)."""
    db.execute(
        text(
            "INSERT INTO workbook_images (workbook_id, id, organization_id, mime, width, height, size, sha256, data, "
            "created_by) SELECT :new, id, organization_id, mime, width, height, size, sha256, data, created_by "
            "FROM workbook_images WHERE workbook_id = :old"
        ),
        {"new": target.id, "old": source.id},
    )
