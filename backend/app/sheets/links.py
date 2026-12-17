"""Hipervínculos (Insertar → Vínculo, Ctrl+K), como Excel: una dirección web o de correo, o un lugar de este libro
(una celda o un rango de una hoja, o un nombre definido), con su información en pantalla.

El vínculo vive en el formato de la celda (clave `lk`), así viaja con ella al copiar, cortar, rellenar, ordenar,
insertar y eliminar, y se deshace como cualquier formato. «Borrar formatos» lo conserva (como Excel: el vínculo
sigue y se va el azul subrayado) y «Borrar todo» lo quita; pegar solo los valores no lo lleva.

Solo se aceptan direcciones que el navegador abre sin riesgo: http, https, mailto, ftp y tel. Un archivo de la
computadora (`file:`), una ruta relativa o un programa (`javascript:`, `data:`…) se rechazan; al importar, la celda
conserva su texto, sin el vínculo, con un aviso.
"""

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

SCHEMES = ("http", "https", "mailto", "ftp", "tel")
MAX_ADDRESS = 2048  # Excel acepta hasta 2,079 caracteres en el cuadro; los navegadores, unos 2,000 sin problemas
MAX_TIP = 255  # la información en pantalla de Excel
MAX_PLACE = 255
# El estilo «Hipervínculo» de Office 2013+ (color `hlink` del tema y subrayado); «Hipervínculo visitado» es 954F72.
LINK_COLOR, VISITED_COLOR = "#0563C1", "#954F72"
LOOK: dict[str, Any] = {"fc": LINK_COLOR, "u": "single"}

_SCHEME = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*):")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_EMAIL = re.compile(r"^[^@\s/:]+@[^@\s/:]+\.[^@\s/:]+$")
_HOST = re.compile(r"^(www\.)?[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+([/:?#].*)?$")


def address(raw: str) -> str | None:
    """La dirección lista para guardar, o None si no es segura. Como Excel, `ana@ejemplo.com` es un correo y
    `www.ejemplo.com` una página (con https)."""
    text = raw.strip()
    if not text or len(text) > MAX_ADDRESS or _CONTROL.search(text):
        return None
    text = text.replace(" ", "%20")
    if m := _SCHEME.match(text):
        scheme = m.group(1).lower()
        if scheme not in SCHEMES or (scheme in ("http", "https", "ftp") and not text[m.end() :].startswith("//")):
            return None
        return scheme + text[m.end() - 1 :] if scheme != m.group(1) else text
    if _EMAIL.match(text):
        return "mailto:" + text
    if _HOST.match(text):
        return "https://" + text
    return None


class Link(BaseModel):
    """`u`: dirección (web, correo…) · `l`: lugar de este libro (`Hoja2!A1`, `'Mis datos'!B2:C4` o un nombre) ·
    `t`: información en pantalla."""

    model_config = ConfigDict(extra="forbid")
    u: str | None = Field(default=None, max_length=MAX_ADDRESS + 16)
    l: str | None = Field(default=None, min_length=1, max_length=MAX_PLACE)  # noqa: E741
    t: str | None = Field(default=None, max_length=MAX_TIP)

    @model_validator(mode="after")
    def _one_target(self) -> "Link":
        if (self.u is None) == (self.l is None):
            raise ValueError("El vínculo lleva una dirección o un lugar del libro.")
        if self.u is not None:
            safe = address(self.u)
            if safe is None:
                raise ValueError("Esa dirección no se puede abrir de forma segura.")
            self.u = safe
        if self.l is not None and (_CONTROL.search(self.l) or not self.l.strip()):
            raise ValueError("Ese lugar del libro no es válido.")
        if self.t is not None and _CONTROL.search(self.t.replace("\n", " ")):
            raise ValueError("La información en pantalla no es válida.")
        self.t = self.t or None
        return self


def remove(style: dict[str, Any] | None) -> dict[str, Any] | None:
    """La celda sin su vínculo ni el azul subrayado que le puso (como «Quitar hipervínculo» de Excel); otro color de
    letra o subrayado doble se quedan."""
    out = {k: v for k, v in (style or {}).items() if k != "lk"}
    if str(out.get("fc", "")).upper() in (LINK_COLOR, VISITED_COLOR):
        out.pop("fc")
    if out.get("u") == "single":
        out.pop("u")
    return out or None


def kept(style: dict[str, Any] | None) -> dict[str, Any] | None:
    """Lo que queda de la celda al borrar sus formatos: el vínculo (como Excel)."""
    return {"lk": style["lk"]} if style and "lk" in style else None


def pasted_formats(source: dict[str, Any] | None, target: dict[str, Any] | None) -> dict[str, Any] | None:
    """Pegar solo formatos (o la brocha): el formato del origen sin su vínculo, y el vínculo que ya tenía el destino."""
    out = {k: v for k, v in (source or {}).items() if k != "lk"}
    if target and "lk" in target:
        out["lk"] = target["lk"]
    return out or None


def from_file(target: str | None, place: str | None = None, tip: str | None = None) -> dict[str, Any] | None:
    """El vínculo de un archivo (XLSX, ODS, XML de Excel 2003, XLS) como lo guarda REQUIEM, o None si no se puede
    abrir sin riesgo (un archivo de la computadora, un programa…). `place` es un lugar de este libro (`Hoja2!A1`);
    con una dirección, es la parte después de `#` (XLSX guarda así `https://x.mx/pagina#seccion`)."""
    target, place = (target or "").strip(), (place or "").strip()
    if target.startswith("#"):
        target, place = "", target[1:]
    data: dict[str, Any] = {"t": _CONTROL.sub(" ", (tip or "").strip())[:MAX_TIP] or None}
    if target:
        if not _SCHEME.match(target):  # en un archivo, sin esquema es una ruta a otro archivo (`datos.xlsx`)
            return None
        data["u"] = target + ("#" + place if place else "")
    elif place:
        data["l"] = place
    else:
        return None
    try:
        return Link.model_validate(data).model_dump(exclude_none=True)
    except ValueError:
        return None
