"""Referencias estructuradas de las tablas, como Excel: `Tabla1[Monto]`, `Tabla1[[#Totales];[Monto]]`, `[@Monto]`.

El lector de fórmulas entrega cada una como una sola pieza y se resuelve al calcular, con la tabla como está en ese
momento: si la tabla crece, se mueve o muestra la fila de totales, la fórmula sigue leyendo lo mismo.

- Sin especificador (`Tabla1[Monto]`, `Tabla1[]` o solo el nombre `Tabla1`): las filas de datos.
- `#Todo` / `#All`: toda la tabla (encabezados, datos y totales); `#Datos` / `#Data`; `#Encabezados` / `#Headers`;
  `#Totales` / `#Totals`; `#Esta fila` / `#This Row` (o `@`): la fila de la fórmula.
- Se pueden juntar `#Encabezados` con `#Datos`, y `#Datos` con `#Totales`. Columnas: una (`[Monto]`) o un rango
  (`[Cantidad]:[Monto]`). Las partes se separan con `,` o `;`.
- En el nombre de una columna, `'` antepuesto escribe literalmente `[`, `]`, `#`, `'` y `@` (`Tabla1[Precio '[MXN']]`).
- Sin el nombre de la tabla (`[@Monto]`) se refiere a la tabla donde está la fórmula.

Los nombres de tabla y de columna no distinguen mayúsculas.
"""

from dataclasses import dataclass
from functools import cached_property
from typing import Any

from app.sheets.calc import xl

# Cómo se escribe cada especificador (en mayúsculas, con un solo espacio) → (clave, en español).
ITEM_WORDS: dict[str, tuple[str, bool]] = {
    "#ALL": ("all", False),
    "#TODO": ("all", True),
    "#DATA": ("data", False),
    "#DATOS": ("data", True),
    "#HEADERS": ("headers", False),
    "#ENCABEZADOS": ("headers", True),
    "#TOTALS": ("totals", False),
    "#TOTALES": ("totals", True),
    "#THIS ROW": ("this_row", False),
    "#ESTA FILA": ("this_row", True),
}
ITEM_TEXT = {
    False: {"all": "#All", "data": "#Data", "headers": "#Headers", "totals": "#Totals", "this_row": "#This Row"},
    True: {"all": "#Todo", "data": "#Datos", "headers": "#Encabezados", "totals": "#Totales", "this_row": "#Esta fila"},
}
# Las combinaciones que acepta Excel.
_COMBOS = frozenset(
    frozenset(x)
    for x in (
        (),
        ("all",),
        ("data",),
        ("headers",),
        ("totals",),
        ("this_row",),
        ("headers", "data"),
        ("data", "totals"),
    )
)
_ESCAPED = frozenset("[]#'@")
# Con estos caracteres (o con espacios al principio o al final), Excel pide la columna entre corchetes dobles.
_SPECIAL = frozenset("\t\n\r,:.[]#'\"{}$^&*+=-<>/;@!()%~`|\\?")


@dataclass(frozen=True)
class Part:
    """Una parte entre corchetes: un especificador (`kind="item"`) o el nombre de una columna (`kind="col"`).
    `start`/`end` son su lugar en el texto de la pieza (para renombrar sin tocar lo demás)."""

    kind: str
    value: str  # clave del especificador o nombre de la columna (sin «'»)
    start: int
    end: int
    spanish: bool = False


@dataclass(frozen=True)
class SRef:
    text: str  # tal como se escribió
    table: str | None  # None = la tabla donde está la fórmula
    items: frozenset[str]
    col0: str | None  # None = todas las columnas
    col1: str | None
    parts: tuple[Part, ...]

    @property
    def head(self) -> int:
        """Dónde empiezan los corchetes (después del nombre de la tabla)."""
        return len(self.table or "")


@dataclass(frozen=True)
class TableGeom:
    """Lo que hace falta de una tabla para resolver sus referencias."""

    name: str
    sheet: str  # nombre de su hoja
    range: tuple[int, int, int, int]
    header: bool
    totals: bool
    columns: tuple[str, ...]

    @cached_property
    def _index(self) -> dict[str, int]:
        return {name.casefold(): i for i, name in enumerate(self.columns)}

    def col(self, name: str) -> int | None:
        """Columna de la hoja con ese nombre de columna de la tabla."""
        i = self._index.get(name.casefold())
        return None if i is None else self.range[1] + i

    def column_name(self, name: str) -> str | None:
        """El nombre de la columna como está en la tabla (con sus mayúsculas)."""
        i = self._index.get(name.casefold())
        return None if i is None else self.columns[i]

    @property
    def data_rows(self) -> tuple[int, int]:
        r0, _, r1, _ = self.range
        return r0 + (1 if self.header else 0), r1 - (1 if self.totals else 0)

    def contains(self, r: int, c: int) -> bool:
        r0, c0, r1, c1 = self.range
        return r0 <= r <= r1 and c0 <= c <= c1


def geom(table: dict[str, Any], sheet: str) -> TableGeom:
    """La tabla como está guardada en su hoja (`workbook_sheets.tables`)."""
    r0, c0, r1, c1 = (int(x) for x in table["range"])
    return TableGeom(
        str(table["name"]),
        sheet,
        (r0, c0, r1, c1),
        bool(table.get("header", True)),
        bool(table.get("totals", False)),
        tuple(str(x["name"]) for x in table.get("columns") or []),
    )


def area(t: TableGeom, s: SRef, row: int) -> tuple[int, int, int, int]:
    """Las celdas de la referencia (r0, c0, r1, c1). `row` es la fila de la fórmula (para «esta fila»).
    #REF! si la columna no existe o la fila pedida no se muestra; #VALUE! si «esta fila» no es una fila de datos."""
    r0, c0, r1, c1 = t.range
    d0, d1 = t.data_rows
    items = s.items
    if not items or items == {"data"}:
        rows = (d0, d1)
    elif items == {"all"}:
        rows = (r0, r1)
    elif items == {"headers"}:
        if not t.header:
            raise xl.REF
        rows = (r0, r0)
    elif items == {"totals"}:
        if not t.totals:
            raise xl.REF
        rows = (r1, r1)
    elif items == {"headers", "data"}:
        rows = (r0, d1)
    elif items == {"data", "totals"}:
        rows = (d0, r1)
    else:  # esta fila
        if not d0 <= row <= d1:
            raise xl.VALUE
        rows = (row, row)
    if s.col0 is None:
        return rows[0], c0, rows[1], c1
    a = t.col(s.col0)
    b = t.col(s.col1) if s.col1 is not None else a
    if a is None or b is None:
        raise xl.REF
    return rows[0], min(a, b), rows[1], max(a, b)


def data_area(t: TableGeom) -> tuple[int, int, int, int]:
    """Las filas de datos (lo que lee el nombre de la tabla solo)."""
    d0, d1 = t.data_rows
    return d0, t.range[1], d1, t.range[3]


# --------------------------------------------------------------------------- lectura


def read(body: str, start: int, bracket: int) -> tuple[SRef, int] | None:
    """Lee la referencia que empieza en `start`: `body[start:bracket]` es el nombre de la tabla (vacío si no lleva) y
    `body[bracket]` es «[». Devuelve la referencia y dónde termina, o None si no es válida."""
    end = _close(body, bracket)
    if end is None:
        return None
    text = body[start:end]
    base = bracket - start + 1
    parsed = _inner(body[bracket + 1 : end - 1], base)
    if parsed is None:
        return None
    parts, cols = parsed
    items = [p.value for p in parts if p.kind == "item"]
    if len(set(items)) != len(items) or frozenset(items) not in _COMBOS or len(cols) > 1:
        return None
    col0 = col1 = None
    if cols:
        first, second = cols[0]
        col0 = first.value
        col1 = second.value if second is not None else None
    return SRef(text, body[start:bracket] or None, frozenset(items), col0, col1, tuple(parts)), end


def _close(body: str, i: int) -> int | None:
    """Fin de los corchetes que abren en `i` (respetando los anidados y los «'»)."""
    depth = 0
    j, n = i, len(body)
    while j < n:
        ch = body[j]
        if ch == "'":
            j += 2
            continue
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return j + 1
        j += 1
    return None


def _close_simple(s: str, i: int) -> int | None:
    """Fin de un corchete sin otros adentro (el de un especificador o una columna)."""
    j, n = i + 1, len(s)
    while j < n:
        ch = s[j]
        if ch == "'":
            j += 2
            continue
        if ch == "[":
            return None
        if ch == "]":
            return j + 1
        j += 1
    return None


def _unescape(text: str) -> str | None:
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch == "'":
            if i + 1 >= n:
                return None
            out.append(text[i + 1])
            i += 2
            continue
        if ch in "[]":
            return None
        out.append(ch)
        i += 1
    return "".join(out)


def _item(text: str, start: int, end: int) -> Part | None:
    found = ITEM_WORDS.get(" ".join(text.split()).upper())
    return None if found is None else Part("item", found[0], start, end, found[1])


def _column(text: str, start: int, end: int) -> Part | None:
    name = _unescape(text)
    return None if not name else Part("col", name, start, end)


Cols = list[tuple[Part, Part | None]]


def _inner(s: str, base: int) -> tuple[list[Part], Cols] | None:
    """Lo que va entre los corchetes de afuera. `base` es su lugar en el texto de la pieza."""
    if not s.strip():
        return [], []
    if s.startswith("@"):
        this = Part("item", "this_row", base, base + 1)
        rest = s[1:]
        if not rest:
            return [this], []
        if rest.lstrip().startswith("["):
            got = _list(rest, base + 1, columns_only=True)
            return None if got is None else ([this, *got[0]], got[1])
        col = _column(rest, base + 1, base + len(s))
        return None if col is None else ([this, col], [(col, None)])
    if s.lstrip().startswith("["):
        return _list(s, base)
    if s.startswith("#"):
        item = _item(s, base, base + len(s))
        return None if item is None else ([item], [])
    col = _column(s, base, base + len(s))
    return None if col is None else ([col], [(col, None)])


def _skip(s: str, i: int) -> int:
    while i < len(s) and s[i].isspace():
        i += 1
    return i


def _list(s: str, base: int, columns_only: bool = False) -> tuple[list[Part], Cols] | None:
    """`[#Totales],[Monto]` o `[Cantidad]:[Monto]`: partes entre corchetes separadas por «,» o «;»."""
    parts: list[Part] = []
    cols: Cols = []
    i, n = 0, len(s)
    while True:
        i = _skip(s, i)
        if i >= n or s[i] != "[":
            return None
        j = _close_simple(s, i)
        if j is None:
            return None
        content = s[i + 1 : j - 1]
        if content.startswith("#"):
            item = _item(content, base + i + 1, base + j - 1)
            if item is None or columns_only:
                return None
            parts.append(item)
        else:
            first = _column(content, base + i + 1, base + j - 1)
            if first is None:
                return None
            parts.append(first)
            second = None
            k = _skip(s, j)
            if k < n and s[k] == ":":
                k = _skip(s, k + 1)
                if k >= n or s[k] != "[":
                    return None
                j = _close_simple(s, k) or 0
                content = s[k + 1 : j - 1] if j else ""
                second = _column(content, base + k + 1, base + j - 1) if j and not content.startswith("#") else None
                if second is None:
                    return None
                parts.append(second)
            cols.append((first, second))
        i = _skip(s, j)
        if i >= n:
            return parts, cols
        if s[i] not in ",;" or columns_only:
            return None
        i += 1


# --------------------------------------------------------------------------- escritura


def escape(name: str) -> str:
    """Un nombre de columna dentro de una referencia: los caracteres especiales llevan «'» antes, como en Excel."""
    return "".join("'" + ch if ch in _ESCAPED else ch for ch in name)


def needs_brackets(name: str) -> bool:
    """Si Excel escribe la columna entre corchetes dobles (`Tabla1[[Total $]]`)."""
    return name != name.strip() or any(ch in _SPECIAL for ch in name)


def column_ref(table: str, column: str) -> str:
    """`Tabla1[Monto]` (o `Tabla1[[Total $]]`)."""
    inner = escape(column)
    return f"{table}[[{inner}]]" if needs_brackets(column) else f"{table}[{inner}]"


def rebuild(s: SRef, table: str | None, columns: dict[int, str], items: str = "keep") -> str:
    """El texto de la referencia con otro nombre de tabla y otros nombres de columna (por índice de parte, ya sin
    escapes), sin tocar lo demás (espacios, separadores). `items`: los especificadores como se escribieron
    («keep»), con sus mayúsculas en el idioma en que se escribieron («canon») o en inglés («en»)."""
    out: list[str] = [table or ""]
    pos = s.head
    for i, p in enumerate(s.parts):
        out.append(s.text[pos : p.start])
        original = s.text[p.start : p.end]
        if p.kind == "col" and i in columns:
            new = escape(columns[i])
            # Tabla1[Monto] o [@Monto]: la columna va sin corchetes propios (con caracteres especiales, los lleva).
            bare = p.start == s.head + 1 or s.text[p.start - 1] == "@"
            out.append(f"[{new}]" if bare and needs_brackets(columns[i]) else new)
        elif p.kind == "item" and items != "keep" and original != "@":
            out.append(ITEM_TEXT[p.spanish and items == "canon"][p.value])
        else:
            out.append(original)
        pos = p.end
    out.append(s.text[pos:])
    return "".join(out)
