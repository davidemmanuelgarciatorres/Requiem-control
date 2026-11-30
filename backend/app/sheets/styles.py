"""Formato de celda validado. Solo se guardan las propiedades distintas a las predeterminadas.

Claves (cortas porque se guardan en cada celda con formato):
b negrita · i cursiva · u subrayado (single|double) · s tachado · ff fuente · fs tamaño · fc color de texto ·
bg relleno · ha alineación horizontal · va alineación vertical · wr ajustar texto · ind sangría ·
nf formato numérico (códigos de Excel: "#,##0.00", "0%", "dd/mm/yyyy"…) · bt/bb/bl/br bordes por lado.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

FONTS = ("Inter", "Arial", "Calibri", "Verdana", "Georgia", "Times New Roman", "Courier New", "Roboto Mono")
Color = str
COLOR_PATTERN = r"^#[0-9A-Fa-f]{6}$"


class Border(BaseModel):
    model_config = ConfigDict(extra="forbid")
    s: Literal["thin", "medium", "thick", "dashed", "dotted", "double"] = "thin"
    c: str = Field(default="#8590A3", pattern=COLOR_PATTERN)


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


def _plain(value: Any) -> Any:
    return value.model_dump() if isinstance(value, BaseModel) else value


def merge_style(old: dict[str, Any] | None, patch: StylePatch) -> dict[str, Any] | None:
    """Aplica un cambio de formato. Los valores `False`/`null` quitan la propiedad (es la predeterminada)."""
    out = dict(old or {})
    for key in patch.model_fields_set:
        value = _plain(getattr(patch, key))
        if value is None or value is False:
            out.pop(key, None)
        else:
            out[key] = value
    return out or None


def validate_style(style: dict[str, Any] | None) -> dict[str, Any] | None:
    """Valida un formato completo (por ejemplo el que se restaura al deshacer)."""
    if not style:
        return None
    return merge_style(None, StylePatch.model_validate(style))
