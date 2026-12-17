"""Los estilos de celda integrados de Excel (Inicio → Estilos de celda).

Las definiciones vienen del estándar ECMA-376 (Office Open XML, parte 1: `presetCellStyles.xml`), con los tres cambios
que Excel hizo desde Office 2013 y que se ven en los archivos que guarda: «Título» sin negrita (con la fuente de los
títulos del tema), «Neutral» con texto 9C5700 y los «60 % - Énfasis» con texto negro. Los colores del tema son los de
Office 2013–2022 (`theme.OFFICE_THEME`) con los mismos tintes que el estándar; el texto negro del tema sobre un relleno
se guarda como #000000 y sin relleno queda automático (la hoja de REQUIEM puede ser oscura), como al importar un XLSX.

Cada estilo dice qué partes del formato incluye (número, alineación, fuente, borde, relleno): aplicarlo cambia solo
esas, con lo que dice el estilo (lo que no dice vuelve a lo predeterminado), y deja las demás como estaban. «Normal»
las incluye todas: deja la celda sin formato. La celda recuerda su estilo (`cn`), como Excel, para guardarlo en el
archivo y marcarlo en la galería.

Ejecutar este módulo escribe los mismos datos para la hoja (TypeScript), desde `backend/`:
    .venv/bin/python -m app.sheets.cell_styles > ../frontend/src/features/spreadsheet/model/cellStyleData.ts
"""

import json
from dataclasses import dataclass, field
from typing import Any

from app.sheets.theme import OFFICE_THEME, tint

# Las claves del formato de REQUIEM (`styles.py`) en cada parte que puede incluir un estilo.
PARTS: dict[str, tuple[str, ...]] = {
    "number": ("nf",),
    "alignment": ("ha", "va", "wr", "ind", "rot", "vt", "sh"),
    "font": ("b", "i", "u", "s", "ff", "fs", "fc", "ts"),
    "border": ("bt", "bb", "bl", "br"),
    "fill": ("bg",),
}
GROUPS = ("goodBad", "dataModel", "titles", "themed", "number")

# Tintes del estándar (los mismos números que guarda Excel).
_T20, _T40, _T60, _T50 = 0.79998168889431442, 0.59999389629810485, 0.39997558519241921, 0.499984740745262
_BLACK, _WHITE = "#000000", "#FFFFFF"


def _theme(i: int, amount: float = 0.0) -> str:
    return "#" + tint(OFFICE_THEME[i], amount)


def _line(s: str, c: str) -> dict[str, str]:
    return {"s": s, "c": c}


def _box(s: str, c: str) -> dict[str, Any]:
    return {k: _line(s, c) for k in ("bt", "bb", "bl", "br")}


@dataclass(frozen=True)
class CellStyle:
    name: str  # el nombre en inglés, el que va en el archivo
    builtin: int  # `builtinId` del estándar
    group: str
    includes: tuple[str, ...]
    look: dict[str, Any] = field(default_factory=dict)


_FFB = ("font", "fill", "border")
_TEXT2 = _theme(3)
_ACCENT1 = _theme(4)

STYLES: tuple[CellStyle, ...] = (
    # Bueno, malo y neutral
    CellStyle("Normal", 0, "goodBad", ("number", "alignment", "font", "border", "fill")),
    CellStyle("Bad", 27, "goodBad", ("font", "fill"), {"fc": "#9C0006", "bg": "#FFC7CE"}),
    CellStyle("Good", 26, "goodBad", ("font", "fill"), {"fc": "#006100", "bg": "#C6EFCE"}),
    CellStyle("Neutral", 28, "goodBad", ("font", "fill"), {"fc": "#9C5700", "bg": "#FFEB9C"}),
    # Datos y modelo
    CellStyle(
        "Calculation", 22, "dataModel", _FFB, {"b": True, "fc": "#FA7D00", "bg": "#F2F2F2", **_box("thin", "#7F7F7F")}
    ),
    CellStyle(
        "Check Cell", 23, "dataModel", _FFB, {"b": True, "fc": _WHITE, "bg": "#A5A5A5", **_box("double", "#3F3F3F")}
    ),
    CellStyle("Explanatory Text", 53, "dataModel", ("font",), {"i": True, "fc": "#7F7F7F"}),
    CellStyle("Input", 20, "dataModel", _FFB, {"fc": "#3F3F76", "bg": "#FFCC99", **_box("thin", "#7F7F7F")}),
    CellStyle("Linked Cell", 24, "dataModel", ("font", "border"), {"fc": "#FA7D00", "bb": _line("double", "#FF8001")}),
    CellStyle("Note", 10, "dataModel", ("fill", "border"), {"bg": "#FFFFCC", **_box("thin", "#B2B2B2")}),
    CellStyle(
        "Output", 21, "dataModel", _FFB, {"b": True, "fc": "#3F3F3F", "bg": "#F2F2F2", **_box("thin", "#3F3F3F")}
    ),
    CellStyle("Warning Text", 11, "dataModel", ("font",), {"fc": "#FF0000"}),
    # Títulos y encabezados
    CellStyle(
        "Heading 1",
        16,
        "titles",
        ("font", "border"),
        {"b": True, "fs": 15, "fc": _TEXT2, "bb": _line("thick", _ACCENT1)},
    ),
    CellStyle(
        "Heading 2",
        17,
        "titles",
        ("font", "border"),
        {"b": True, "fs": 13, "fc": _TEXT2, "bb": _line("thick", _theme(4, _T50))},
    ),
    CellStyle(
        "Heading 3", 18, "titles", ("font", "border"), {"b": True, "fc": _TEXT2, "bb": _line("medium", _theme(4, _T60))}
    ),
    CellStyle("Heading 4", 19, "titles", ("font",), {"b": True, "fc": _TEXT2}),
    CellStyle("Title", 15, "titles", ("font",), {"fs": 18, "fc": _TEXT2}),
    CellStyle(
        "Total",
        25,
        "titles",
        ("font", "border"),
        {"b": True, "bt": _line("thin", _ACCENT1), "bb": _line("double", _ACCENT1)},
    ),
    # Estilos de celda temáticos: 20 %, 40 % y 60 % de cada énfasis y el énfasis.
    *(
        CellStyle(
            f"{pct}% - Accent{k}",
            29 + 4 * (k - 1) + step,
            "themed",
            ("font", "fill"),
            {"fc": _BLACK, "bg": _theme(3 + k, amount)},  # texto 1 del tema (negro), también en los de 60 %
        )
        for step, pct, amount in ((1, 20, _T20), (2, 40, _T40), (3, 60, _T60))
        for k in range(1, 7)
    ),
    *(
        CellStyle(f"Accent{k}", 29 + 4 * (k - 1), "themed", ("font", "fill"), {"fc": _WHITE, "bg": _theme(3 + k)})
        for k in range(1, 7)
    ),
    # Formato de número (los códigos de contabilidad como los usa Excel en español de México).
    CellStyle("Comma", 3, "number", ("number",), {"nf": '_-* #,##0.00_-;-* #,##0.00_-;_-* "-"??_-;_-@_-'}),
    CellStyle("Comma [0]", 6, "number", ("number",), {"nf": '_-* #,##0_-;-* #,##0_-;_-* "-"_-;_-@_-'}),
    CellStyle("Currency", 4, "number", ("number",), {"nf": '_-$* #,##0.00_-;-$* #,##0.00_-;_-$* "-"??_-;_-@_-'}),
    CellStyle("Currency [0]", 7, "number", ("number",), {"nf": '_-$* #,##0_-;-$* #,##0_-;_-$* "-"_-;_-@_-'}),
    CellStyle("Percent", 5, "number", ("number",), {"nf": "0%"}),
)
BY_NAME: dict[str, CellStyle] = {s.name: s for s in STYLES}
BY_BUILTIN: dict[int, CellStyle] = {s.builtin: s for s in STYLES}
NAMES: tuple[str, ...] = tuple(s.name for s in STYLES if s.name != "Normal")  # los que recuerda una celda


def patch_for(name: str) -> dict[str, Any]:
    """El cambio de formato que hace aplicar el estilo: cada clave de las partes que incluye toma el valor del estilo
    (o vuelve a lo predeterminado) y la celda recuerda el estilo («Normal» lo quita)."""
    style = BY_NAME[name]
    patch: dict[str, Any] = {key: style.look.get(key) for part in style.includes for key in PARTS[part]}
    patch["cn"] = None if name == "Normal" else name
    return patch


def typescript() -> str:
    """Los mismos estilos para la galería de la hoja (archivo generado; una prueba revisa que no se desfase)."""
    rows = []
    for s in STYLES:
        item = {"name": s.name, "group": s.group, "includes": list(s.includes), "look": s.look}
        rows.append("  " + json.dumps(item, ensure_ascii=False, separators=(", ", ": ")) + ",")
    return (
        "/**\n"
        " * Los estilos de celda integrados de Excel (Inicio → Estilos de celda), en el orden de su galería.\n"
        " * Archivo generado desde el servidor (backend/app/sheets/cell_styles.py, que explica de dónde salen);\n"
        " * no se edita a mano.\n"
        " */\n"
        "import type { CellStyleDef } from './cellStyles';\n\n"
        "export const CELL_STYLE_DATA: CellStyleDef[] = [\n" + "\n".join(rows) + "\n];\n"
    )


if __name__ == "__main__":
    print(typescript(), end="")
