"""Ordenar (Datos → Ordenar, Inicio → Ordenar y filtrar), como Excel.

Orden ascendente de Excel: números (y fechas, que son números) de menor a mayor → textos → valores lógicos
(FALSO antes que VERDADERO) → errores (todos iguales) → celdas vacías. En descendente se invierte, salvo las celdas
vacías, que siempre quedan al final. El orden es estable: lo que empata conserva el orden que tenía.

Textos, carácter por carácter (por eso «A100» va antes que «A11», como en Excel): signos de puntuación y símbolos,
luego dígitos, luego letras. Sin distinguir mayúsculas, salvo que se pida (entonces la minúscula va primero). Una
letra con acento va después de la misma letra sin acento y antes de la siguiente («e» < «é» < «f»); en un libro en
español la «ñ» es una letra entre la «n» y la «o». El apóstrofo y el guion no cuentan; si dos textos solo se
distinguen por ellos, va primero el que no los tiene.

Además de por valores se puede ordenar por color de relleno o de fuente (un color arriba o abajo) y por una lista
personalizada (meses, días o una propia): lo que no está en la lista va después, en el orden normal.
"""

import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import WorkbookSheet
from app.sheets.calc import numfmt
from app.sheets.display import display
from app.sheets.refs import Rect

MAX_LEVELS = 64  # niveles de un orden, como en Excel
MAX_LIST = 1_000  # elementos de una lista personalizada
MAX_LINES = 200_000  # filas (o columnas) que se ordenan de una vez
MAX_LABELS = 500  # columnas de las que se devuelve el título para el diálogo
MAX_COLORS = 32  # colores distintos por columna que se ofrecen para ordenar por color
HEADER_SCAN = 20  # filas debajo de la primera que se miran para adivinar si hay encabezados

# Orden de Excel para los signos ASCII (el apóstrofo y el guion no cuentan): primero el espacio.
_PUNCT = {ch: i for i, ch in enumerate(' !"#$%&()*,./:;?@[\\]^_`{|}~+<=>')}
_IGNORED = frozenset("'-")
_SYMBOL, _DIGIT, _LETTER = 0, 1, 2
_TILDE = "̃"
# Lo que distingue visualmente una fila de títulos (negrita, color, borde inferior…).
_LOOK = ("b", "i", "u", "fc", "bg", "fs", "ff", "bb")

_ROWS_SQL = "SELECT DISTINCT row FROM sheet_cells WHERE sheet_id = :s AND input IS NOT NULL AND col BETWEEN :a AND :b"
_COLS_SQL = "SELECT DISTINCT col FROM sheet_cells WHERE sheet_id = :s AND input IS NOT NULL AND row BETWEEN :a AND :b"
_EXTENT_SQL = (
    "SELECT max(row) AS r, max(col) AS c FROM sheet_cells WHERE sheet_id = :s "
    "AND row BETWEEN :r0 AND :r1 AND col BETWEEN :c0 AND :c1"
)
_TOP_SQL = (
    "SELECT row, col, input, value, style FROM sheet_cells WHERE sheet_id = :s "
    "AND row BETWEEN :r0 AND :r1 AND col BETWEEN :c0 AND :c1 ORDER BY row, col"
)
_ANY_SQL = (
    "SELECT 1 FROM sheet_cells WHERE sheet_id = :s AND input IS NOT NULL "
    "AND row BETWEEN :r0 AND :r1 AND col BETWEEN :c0 AND :c1 LIMIT 1"
)
_COLORS_SQL = (
    "SELECT DISTINCT col, upper(style->>'bg') AS bg, upper(style->>'fc') AS fc FROM sheet_cells "
    "WHERE sheet_id = :s AND row BETWEEN :r0 AND :r1 AND col BETWEEN :c0 AND :c1 "
    "AND (style->>'bg' IS NOT NULL OR style->>'fc' IS NOT NULL) LIMIT 5000"
)


def _weight(kind: int, w: int) -> int:
    return kind * 10_000_000 + w


@lru_cache(maxsize=16_384)
def _units(ch: str, spanish: bool) -> tuple[tuple[int, tuple[int, ...], int], ...]:
    """Unidades de orden de un carácter: (peso principal, acentos, 1 si es mayúscula)."""
    if ch in _PUNCT:
        return ((_weight(_SYMBOL, _PUNCT[ch]), (), 0),)
    parts = unicodedata.normalize("NFKD", ch)
    bases = [x for x in parts if not unicodedata.combining(x)]
    marks = [x for x in parts if unicodedata.combining(x)]
    if not bases:  # una marca suelta
        return ((_weight(_SYMBOL, 1000 + ord(ch)), (), 0),)
    out: list[tuple[int, tuple[int, ...], int]] = []
    for i, base in enumerate(bases):
        upper = 1 if base.isupper() else 0
        accents = marks if i == len(bases) - 1 else []
        for f in base.casefold():
            digit = unicodedata.decimal(f, None)
            if f in _PUNCT:
                w = _weight(_SYMBOL, _PUNCT[f])
            elif digit is not None:
                w = _weight(_DIGIT, digit)
            elif f.isalpha():
                extra = 0
                if spanish and f == "n" and _TILDE in accents:  # la ñ es otra letra, no una n con acento
                    extra = 1
                    accents = [m for m in accents if m != _TILDE]
                w = _weight(_LETTER, ord(f) * 2 + extra)
            else:
                w = _weight(_SYMBOL, 1000 + ord(f))
            out.append((w, tuple(ord(m) for m in accents), upper))
            accents = []
    return tuple(out)


def text_key(s: str, *, case_sensitive: bool = False, spanish: bool = True) -> tuple[Any, ...]:
    """Clave para ordenar un texto como Excel: letras y signos; luego acentos; luego (si se pide) mayúsculas; al
    final, cuántos apóstrofos y guiones tenía."""
    primary: list[int] = []
    accents: list[tuple[int, ...]] = []
    case: list[int] = []
    ignored = 0
    for ch in s:
        if ch in _IGNORED:
            ignored += 1
            continue
        for w, acc, up in _units(ch, spanish):
            primary.append(w)
            accents.append(acc)
            case.append(up)
    return (tuple(primary), tuple(accents), tuple(case) if case_sensitive else (), ignored)


def value_key(value: dict[str, Any] | None, *, case_sensitive: bool = False, spanish: bool = True) -> Any:
    """Clave de un valor de celda (None = vacía): números → textos → lógicos → errores."""
    if not value:
        return None
    t, v = value.get("t"), value.get("v")
    if t == "n":
        return (0, float(v or 0))
    if t == "s":
        return (1, text_key(str(v if v is not None else ""), case_sensitive=case_sensitive, spanish=spanish))
    if t == "b":
        return (2, bool(v))
    if t == "e":
        return (3,)
    return None


@dataclass
class Line:
    """Una fila (o columna) que se ordena: su posición y sus celdas por índice en el otro eje."""

    index: int
    cells: dict[int, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Key:
    index: int
    by: Literal["values", "fill", "color"] = "values"
    descending: bool = False
    color: str | None = None
    order: tuple[str, ...] | None = None


def _color_of(x: Any, prop: str) -> str | None:
    got = (x.style or {}).get(prop) if x is not None else None
    return got.upper() if isinstance(got, str) else None


def _pass(lines: list[Line], key: Key, case_sensitive: bool, spanish: bool) -> list[Line]:
    """Un ordenamiento estable por una sola clave."""
    if key.by in ("fill", "color"):
        prop = "bg" if key.by == "fill" else "fc"
        target = key.color.upper() if key.color else None
        hit = [ln for ln in lines if _color_of(ln.cells.get(key.index), prop) == target]
        miss = [ln for ln in lines if _color_of(ln.cells.get(key.index), prop) != target]
        return miss + hit if key.descending else hit + miss
    positions: dict[str, int] = {}
    for i, item in enumerate(key.order or ()):
        positions.setdefault(item.strip().casefold(), i)
    listed: list[tuple[int, Line]] = []
    rest: list[tuple[Any, Line]] = []
    blank: list[Line] = []
    for line in lines:
        x = line.cells.get(key.index)
        value = x.value if x is not None else None
        k = value_key(value, case_sensitive=case_sensitive, spanish=spanish)
        if k is None:
            blank.append(line)
            continue
        if positions and value is not None and value.get("t") == "s":
            pos = positions.get(str(value.get("v")).strip().casefold())
            if pos is not None:
                listed.append((pos, line))
                continue
        rest.append((k, line))
    listed.sort(key=lambda p: p[0], reverse=key.descending)
    rest.sort(key=lambda p: p[0], reverse=key.descending)
    return [ln for _, ln in listed] + [ln for _, ln in rest] + blank


def order(lines: list[Line], keys: Iterable[Key], *, case_sensitive: bool = False, spanish: bool = True) -> list[Line]:
    """Las líneas en su nuevo orden: la primera clave manda; las siguientes deciden los empates."""
    out = list(lines)
    for key in reversed(list(keys)):
        out = _pass(out, key, case_sensitive, spanish)
    return out


# --------------------------------------------------------------------------- el rango que se ordena


def current_region(db: Session, sheet: WorkbookSheet, rect: Rect) -> Rect:
    """La «región actual» de Excel: el bloque de datos alrededor de la selección, hasta las filas y columnas
    vacías que lo rodean (las celdas en diagonal también cuentan)."""
    last_r, last_c = sheet.row_count - 1, sheet.col_count - 1
    r0, c0, r1, c1 = rect.r0, rect.c0, min(rect.r1, last_r), min(rect.c1, last_c)
    for _ in range(1_000):  # termina en pocas vueltas; el tope solo evita un ciclo sin fin ante un error
        rows = set(db.execute(text(_ROWS_SQL), {"s": sheet.id, "a": max(0, c0 - 1), "b": c1 + 1}).scalars())
        n_r0, n_r1 = r0, r1
        while n_r0 > 0 and n_r0 - 1 in rows:
            n_r0 -= 1
        while n_r1 < last_r and n_r1 + 1 in rows:
            n_r1 += 1
        cols = set(db.execute(text(_COLS_SQL), {"s": sheet.id, "a": max(0, n_r0 - 1), "b": n_r1 + 1}).scalars())
        n_c0, n_c1 = c0, c1
        while n_c0 > 0 and n_c0 - 1 in cols:
            n_c0 -= 1
        while n_c1 < last_c and n_c1 + 1 in cols:
            n_c1 += 1
        if (n_r0, n_c0, n_r1, n_c1) == (r0, c0, r1, c1):
            break
        r0, c0, r1, c1 = n_r0, n_c0, n_r1, n_c1
    return Rect(r0, c0, r1, c1)


def trim(db: Session, sheet: WorkbookSheet, rect: Rect) -> Rect | None:
    """El rango sin las filas y columnas vacías del final (columnas o filas completas → solo hasta los datos).
    None si no tiene ninguna celda."""
    rect = Rect(rect.r0, rect.c0, min(rect.r1, sheet.row_count - 1), min(rect.c1, sheet.col_count - 1))
    ext = db.execute(
        text(_EXTENT_SQL), {"s": sheet.id, "r0": rect.r0, "r1": rect.r1, "c0": rect.c0, "c1": rect.c1}
    ).one()
    if ext.r is None:
        return None
    return Rect(rect.r0, rect.c0, ext.r, ext.c)


def _text_value(x: Any) -> bool:
    value = x.value if x is not None else None
    if not value:
        return False
    return value.get("t") == "s" and bool(str(value.get("v") or "").strip())


def _look(x: Any) -> tuple[Any, ...]:
    style = (x.style or {}) if x is not None else {}
    return tuple(style.get(k) for k in _LOOK)


def guess_header(first: dict[int, Any], below: list[dict[int, Any]], cols: range) -> bool:
    """¿La primera fila son títulos? Como Excel: todas sus celdas son textos y, en alguna columna, los datos de
    abajo no son textos (números, fechas…), o toda la primera fila tiene un mismo formato (negrita, relleno,
    borde…) que casi no aparece abajo."""
    if not below or not all(_text_value(first.get(c)) for c in cols):
        return False
    for c in cols:
        x = next((row[c] for row in below if c in row and row[c].value), None)
        if x is not None and x.value.get("t") != "s":
            return True
    looks = {_look(first.get(c)) for c in cols}
    plain = _look(None)
    if len(looks) != 1 or plain in looks:
        return False
    title = looks.pop()
    under = [_look(row.get(c)) for row in below for c in cols]
    return sum(1 for x in under if x == title) * 2 < len(under)


def describe(
    db: Session, sheet: WorkbookSheet, rect: Rect, settings: dict[str, Any], *, expand: bool
) -> dict[str, Any]:
    """Lo que necesita el diálogo «Ordenar» (y Ordenar de A a Z): el rango (con `expand`, la región actual de la
    selección), si parece tener encabezados, el título y el tipo de dato de cada columna y sus colores."""
    region = current_region(db, sheet, rect) if expand else rect
    used = trim(db, sheet, region)
    bounds = {"s": sheet.id, "r0": region.r0, "r1": region.r1, "c0": region.c0, "c1": region.c1}
    if used is None or db.execute(text(_ANY_SQL), bounds).first() is None:  # sin datos (solo formato o nada)
        return {"range": region.to_list(), "empty": True, "header": False, "labels": [], "kinds": [], "colors": {}}
    cols = range(used.c0, min(used.c1, used.c0 + MAX_LABELS - 1) + 1)
    rows_seen = min(used.r1, used.r0 + HEADER_SCAN)
    grid: dict[int, dict[int, Any]] = {}
    for row in db.execute(
        text(_TOP_SQL), {"s": sheet.id, "r0": used.r0, "r1": rows_seen, "c0": cols.start, "c1": cols.stop - 1}
    ):
        grid.setdefault(row.row, {})[row.col] = row
    first = grid.get(used.r0, {})
    below = [grid.get(r, {}) for r in range(used.r0 + 1, rows_seen + 1)]
    header = guess_header(first, below, cols)
    labels = []
    for c in cols:
        title = first.get(c)
        labels.append(display(title.value, (title.style or {}).get("nf"), settings) if title is not None else "")
    kinds = []
    for c in cols:
        sample: Any = next((line[c] for line in below if c in line and line[c].value), None)
        if sample is not None and sample.value.get("t") == "n":
            kinds.append("date" if numfmt.date_kind((sample.style or {}).get("nf")) else "number")
        else:
            kinds.append("text")
    colors: dict[str, dict[str, list[str]]] = {}
    for found in db.execute(
        text(_COLORS_SQL), {"s": sheet.id, "r0": used.r0, "r1": used.r1, "c0": cols.start, "c1": cols.stop - 1}
    ):
        entry = colors.setdefault(str(found.col), {"fill": [], "font": []})
        for kind, color in (("fill", found.bg), ("font", found.fc)):
            if color and color not in entry[kind] and len(entry[kind]) < MAX_COLORS:
                entry[kind].append(color)
    for entry in colors.values():
        entry["fill"].sort()
        entry["font"].sort()
    return {
        "range": used.to_list(),
        "empty": False,
        "header": header,
        "labels": labels,
        "kinds": kinds,
        "colors": colors,
    }
