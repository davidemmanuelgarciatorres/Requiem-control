"""Genera los 60 estilos de tabla de Excel para la hoja (TypeScript) y para el servidor (Python).

Los estilos (claros 1–21, medios 1–28 y oscuros 1–11) los define el estándar ECMA-376 (Office Open XML, parte 1) en
`presetTableStyles.xml`. Ese archivo viene, por ejemplo, con Apache POI (licencia Apache 2.0):
poi-ooxml/src/main/resources/org/apache/poi/xssf/usermodel/presetTableStyles.xml

Uso (desde la raíz del repositorio):
    python3 scripts/table_styles.py ruta/a/presetTableStyles.xml \
        > frontend/src/features/spreadsheet/model/tableStyleData.ts
    python3 scripts/table_styles.py ruta/a/presetTableStyles.xml --python > backend/app/sheets/table_style_data.py
    (cd backend && ruff format app/sheets/table_style_data.py)

Solo lee ese XML del estándar (con ElementTree, sin red ni dependencias). Los `dxfId` de cada estilo cuentan desde 1.
"""

import sys
import xml.etree.ElementTree as ET

# Partes de una tabla en el orden en que Excel las aplica (cada una puede cambiar lo que puso la anterior).
PARTS = {
    "wholeTable": "whole",
    "firstColumnStripe": "colStripe1",
    "secondColumnStripe": "colStripe2",
    "firstRowStripe": "rowStripe1",
    "secondRowStripe": "rowStripe2",
    "lastColumn": "lastCol",
    "firstColumn": "firstCol",
    "headerRow": "header",
    "totalRow": "totals",
}
SIDES = {"top": "bt", "bottom": "bb", "left": "bl", "right": "br", "horizontal": "bh", "vertical": "bv"}
FAMILIES = ("Light", "Medium", "Dark")
HEADER = """/**
 * Los 60 estilos de tabla de Excel (claros 1–21, medios 1–28 y oscuros 1–11) tal como los define el estándar
 * ECMA-376 (Office Open XML, parte 1: presetTableStyles.xml). Archivo generado con scripts/table_styles.py;
 * no se edita a mano.
 *
 * Cada estilo lista sus partes en el orden en que se aplican. Colores: índice del tema de Office (0 fondo 1,
 * 1 texto 1, 2 fondo 2, 3 texto 2, 4–9 acentos 1–6) y, si lo lleva, el tinte que lo aclara (+) u oscurece (-).
 * Bordes: «grosor color»; `bh` y `bv` son las líneas de adentro (entre filas y entre columnas).
 */
"""


def color(el: ET.Element) -> str:
    """Índice del tema y tinte: «4», «4+0.8», «0-0.15»."""
    if el.get("rgb") is not None or el.get("theme") is None:
        raise SystemExit(f"color sin tema: {el.attrib}")
    tint = round(float(el.get("tint", "0")), 3)
    if not tint:
        return el.get("theme", "")
    return f"{el.get('theme')}{'+' if tint > 0 else ''}{tint:g}"


def part(dxf: ET.Element) -> dict[str, str | int]:
    out: dict[str, str | int] = {}
    font = dxf.find("font")
    if font is not None:
        for ch in font:
            if ch.tag == "b":
                out["b"] = 1
            elif ch.tag == "color":
                out["fc"] = color(ch)
            else:
                raise SystemExit(f"fuente con {ch.tag}")
    fill = dxf.find("fill/patternFill")
    if fill is not None:
        if fill.get("patternType") != "solid":
            raise SystemExit("relleno que no es sólido")
        fg = fill.find("fgColor")
        if fg is None:
            raise SystemExit("relleno sin color")
        out["bg"] = color(fg)
    border = dxf.find("border")
    if border is not None:
        for side in border:
            c = side.find("color")
            if side.get("style") is None or c is None:
                continue
            out[SIDES[side.tag]] = f"{side.get('style')} {color(c)}"
    return out


def literal(p: dict[str, str | int]) -> str:
    return "{ " + ", ".join(f"{k}: {v if isinstance(v, int) else repr(v)}" for k, v in p.items()) + " }"


PY_HEADER = '''"""Los 60 estilos de tabla de Excel (claros 1–21, medios 1–28 y oscuros 1–11) tal como los define el
estándar ECMA-376 (Office Open XML, parte 1: presetTableStyles.xml). Archivo generado con scripts/table_styles.py; no
se edita a mano. Es lo mismo que frontend/src/features/spreadsheet/model/tableStyleData.ts (ver ahí el formato).
"""

'''


def main(path: str, python: bool = False) -> None:
    root = ET.parse(path).getroot()  # noqa: S314 (el XML del estándar que descarga quien mantiene el código)
    styles: dict[str, dict[str, dict[str, str | int]]] = {}
    for st in root:
        if not st.tag.startswith("TableStyle"):
            continue  # los de tablas dinámicas, cuando lleguen
        found = st.find("dxfs")
        dxfs = list(found) if found is not None else []
        parts: dict[str, dict[str, str | int]] = {}
        for el in st.iter("tableStyleElement"):
            kind = el.get("type", "")
            if kind not in PARTS or el.get("size") not in (None, "1"):
                raise SystemExit(f"{st.tag}: parte {kind} no prevista")
            parts[PARTS[kind]] = part(dxfs[int(el.get("dxfId", "0")) - 1])
        styles[st.tag] = {name: parts[name] for name in PARTS.values() if name in parts}

    def order(name: str) -> tuple[int, int]:
        family = next(f for f in FAMILIES if name.startswith(f"TableStyle{f}"))
        return FAMILIES.index(family), int(name.removeprefix(f"TableStyle{family}"))

    if python:
        print(PY_HEADER, end="")
        print("STYLES: dict[str, dict[str, dict[str, str | int]]] = {")
        for name in sorted(styles, key=order):
            print(f'    "{name}": {{')
            for pname, p in styles[name].items():
                print(f'        "{pname}": {{{", ".join(f"{k!r}: {v!r}" for k, v in p.items())}}},')
            print("    },")
        print("}")
        return
    print(HEADER, end="")
    print("import type { TableStyleDef } from './tables';")
    print()
    print("export const TABLE_STYLE_DATA: Record<string, TableStyleDef> = {")
    for name in sorted(styles, key=order):
        print(f"  {name}: {{")
        for pname, p in styles[name].items():
            print(f"    {pname}: {literal(p)},")
        print("  },")
    print("};")


if __name__ == "__main__":
    main(sys.argv[1], "--python" in sys.argv[2:])
