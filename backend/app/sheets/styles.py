"""Formato de celda validado. Solo se guardan las propiedades distintas a las predeterminadas.

Claves (cortas porque se guardan en cada celda con formato):
b negrita · i cursiva · u subrayado (single|double) · s tachado · ff fuente · fs tamaño · fc color de texto ·
bg relleno · ha alineación horizontal · va alineación vertical · wr ajustar texto · ind sangría ·
nf formato numérico (códigos de Excel: "#,##0.00", "0%", "dd/mm/yyyy"…) · bt/bb/bl/br bordes por lado ·
ts subíndice o superíndice (sub|super) · rot texto girado (grados de -90 a 90; positivo = hacia arriba, como Excel) ·
vt texto vertical (letras una debajo de otra) · sh reducir hasta ajustar · cn estilo de celda integrado de Excel que
tiene la celda (su nombre en inglés: «Good», «Heading 1»; ver `cell_styles.py`) · lk hipervínculo de la celda
({u: dirección} o {l: lugar del libro}, con t: información en pantalla; ver `links.py`) · im imagen en la celda
(Insertar → Imagen en celda: {id: imagen del libro, alt: texto alternativo}; se ajusta a la celda sin deformarse) ·
cb casilla (Insertar → Casilla: VERDADERO se ve marcada; FALSO o vacía, sin marcar).
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.sheets import cell_styles
from app.sheets.links import Link

FONTS = ("Inter", "Arial", "Calibri", "Verdana", "Georgia", "Times New Roman", "Courier New", "Roboto Mono")
Color = str
COLOR_PATTERN = r"^#[0-9A-Fa-f]{6}$"


class Border(BaseModel):
    model_config = ConfigDict(extra="forbid")
    s: Literal["thin", "medium", "thick", "dashed", "dotted", "double"] = "thin"
    c: str = Field(default="#8590A3", pattern=COLOR_PATTERN)


class CellImage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[0-9a-f-]{36}$")
    alt: str = Field(default="", max_length=1000)


class StylePatch(BaseModel):
    """Cambio de formato: una clave con valor la establece; con `null`, la quita."""

    model_config = ConfigDict(extra="forbid")
    b: bool | None = None
    i: bool | None = None
    u: Literal["single", "double"] | None = None
    s: bool | None = None
    ff: Literal[FONTS] | None = None  # type: ignore[valid-type]
    fs: int | None = Field(default=None, ge=6, le=72)
    fc: str | None = Field(default=None, pattern=COLOR_PATTERN)
    bg: str | None = Field(default=None, pattern=COLOR_PATTERN)
    ha: Literal["left", "center", "right", "justify"] | None = None
    va: Literal["top", "middle", "bottom"] | None = None
    wr: bool | None = None
    ind: int | None = Field(default=None, ge=0, le=15)
    nf: str | None = Field(default=None, min_length=1, max_length=64, pattern=r"^[^\x00-\x1f]+$")
    bt: Border | None = None
    bb: Border | None = None
    bl: Border | None = None
    br: Border | None = None
    ts: Literal["sub", "super"] | None = None
    rot: int | None = Field(default=None, ge=-90, le=90)
    vt: bool | None = None
    sh: bool | None = None
    cn: str | None = None
    lk: Link | None = None
    im: CellImage | None = None
    cb: bool | None = None  # Insertar → Casilla (VERDADERO marcada; FALSO o vacía, sin marcar)

    @field_validator("cn")
    @classmethod
    def _known_style(cls, v: str | None) -> str | None:
        if v is not None and v not in cell_styles.NAMES:
            raise ValueError("Ese estilo de celda no existe.")
        return v

    @field_validator("rot")
    @classmethod
    def _no_rotation(cls, v: int | None) -> int | None:
        return v or None  # 0 grados = sin girar (lo predeterminado)

    @field_validator("cb")
    @classmethod
    def _no_checkbox(cls, v: bool | None) -> bool | None:
        return v or None  # `false` = quitar la casilla


def _plain(value: Any) -> Any:
    return value.model_dump(exclude_none=True) if isinstance(value, BaseModel) else value


def merge_style(old: dict[str, Any] | None, patch: StylePatch) -> dict[str, Any] | None:
    """Aplica un cambio de formato. Los valores `False`/`null` quitan la propiedad (es la predeterminada)."""
    out = dict(old or {})
    for key in patch.model_fields_set:
        value = _plain(getattr(patch, key))
        if value is None or value is False:
            out.pop(key, None)
        else:
            out[key] = value
    if "rot" in out and "vt" in out:  # girado o vertical: en Excel es una sola propiedad; gana lo que se pidió
        out.pop("rot" if "vt" in patch.model_fields_set else "vt")
    return out or None


def validate_style(style: dict[str, Any] | None) -> dict[str, Any] | None:
    """Valida un formato completo (por ejemplo el que se restaura al deshacer)."""
    if not style:
        return None
    return merge_style(None, StylePatch.model_validate(style))


def from_excel_rotation(value: float | None) -> dict[str, Any]:
    """El giro del texto como lo guardan Excel y los .xls (textRotation: 1 a 90 hacia arriba, 91 a 180 hacia abajo
    —91 es 1 grado hacia abajo— y 255 texto vertical) en las claves de REQUIEM."""
    v = int(value or 0)
    if v == 255:
        return {"vt": True}
    if 0 < v <= 90:
        return {"rot": v}
    if 90 < v <= 180:
        return {"rot": 90 - v}
    return {}


def excel_rotation(st: dict[str, Any]) -> int:
    """El textRotation de Excel para un formato (0 si el texto no gira)."""
    if st.get("vt"):
        return 255
    rot = int(st.get("rot") or 0)
    return rot if rot >= 0 else 90 - rot
