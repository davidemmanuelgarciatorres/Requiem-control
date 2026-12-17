"""Ajuste de referencias, como hacen Excel y Google Sheets.

Se trabaja sobre las piezas del texto: solo cambian las referencias; los nombres de funciones, los textos y los
espacios quedan exactamente como los escribió la persona. Una referencia que deja de existir se vuelve `#REF!`.
"""

from collections.abc import Callable
from dataclasses import replace

from app.sheets.calc import structured as st
from app.sheets.calc.lexer import Ref, Token, is_formula, ref_text, tokenize
from app.sheets.calc.xl import XlError
from app.sheets.refs import MAX_COLS, MAX_ROWS, Rect, Steps

Adjust = Callable[[Ref], Ref | None]


def rewrite(formula: str, decimal: str, fn: Adjust) -> str:
    """Aplica `fn` a cada referencia (None = ya no existe). Devuelve el mismo texto si nada cambió."""
    if not is_formula(formula):
        return formula
    parts = ["="]
    changed = False
    for t in tokenize(formula[1:], decimal):
        if t.kind == "ref" and t.ref is not None:
            new = fn(t.ref)
            if new is None:
                parts.append("#REF!")
                changed = True
                continue
            if new != t.ref:
                parts.append(_keep_sheet_spelling(t.text, t.ref, new))
                changed = True
                continue
        parts.append(t.text)
    return "".join(parts) if changed else formula


def rename_name(formula: str, decimal: str, old: str, new: str) -> str:
    """Cambia el nombre definido `old` por `new` (sin distinguir mayúsculas). Devuelve el mismo texto si no lo usa."""
    if not is_formula(formula):
        return formula
    parts = ["="]
    changed = False
    for t in tokenize(formula[1:], decimal):
        if t.kind == "name" and t.text.upper() == old.upper():
            parts.append(new)
            changed = True
        else:
            parts.append(t.text)
    return "".join(parts) if changed else formula


# --------------------------------------------------------------------------- tablas


def tables(formula: str, decimal: str, fn: Callable[[Token], str | None]) -> str:
    """Cambia las referencias a tablas y los nombres escritos solos con `fn(pieza)`: el texto nuevo, o None para
    dejarla igual. Devuelve el mismo texto si nada cambió."""
    if not is_formula(formula):
        return formula
    parts = ["="]
    changed = False
    for t in tokenize(formula[1:], decimal):
        new = fn(t) if t.kind in ("sref", "name") else None
        if new is not None and new != t.text:
            parts.append(new)
            changed = True
        else:
            parts.append(t.text)
    return "".join(parts) if changed else formula


def rename_table(formula: str, decimal: str, old: str, new: str) -> str:
    """La tabla `old` ahora se llama `new`: en `Ventas[Monto]` y en el nombre escrito solo (`SUMA(Ventas)`)."""
    key = old.casefold()

    def fn(t: Token) -> str | None:
        if t.kind == "name":
            return new if t.text.casefold() == key else None
        s = t.sref
        if s is not None and s.table is not None and s.table.casefold() == key:
            return new + t.text[s.head :]
        return None

    return tables(formula, decimal, fn)


def rename_columns(formula: str, decimal: str, table: str, names: dict[str, str], home: str | None) -> str:
    """Columnas de la tabla `table` que cambiaron de nombre (`names`: nombre anterior sin mayúsculas → nuevo).
    `home` es la tabla donde está la fórmula (las referencias sin nombre de tabla, `[@Monto]`, son de ella)."""
    key = table.casefold()

    def fn(t: Token) -> str | None:
        s = t.sref
        owner = None if s is None else (s.table if s.table is not None else home)
        if s is None or owner is None or owner.casefold() != key:
            return None
        cols = {
            i: names[p.value.casefold()]
            for i, p in enumerate(s.parts)
            if p.kind == "col" and p.value.casefold() in names
        }
        return st.rebuild(s, s.table, cols) if cols else None

    return tables(formula, decimal, fn)


def short_this_row(formula: str, decimal: str, home: str | None) -> str:
    """«Esta fila» como la muestra Excel: `Tabla1[[#This Row],[Monto]]` (así va en el archivo) → `[@Monto]` dentro de
    la tabla `home` y `Tabla1[@Monto]` fuera; también un rango de columnas (`[@[Cantidad]:[Monto]]`) y la fila entera
    (`[@]`)."""
    key = home.casefold() if home else None

    def fn(t: Token) -> str | None:
        s = t.sref
        if s is None or s.items != frozenset({"this_row"}) or t.text[s.head :].startswith("[@"):
            return None
        table = "" if s.table is None or (key is not None and s.table.casefold() == key) else s.table
        if s.col0 is None:
            return f"{table}[@]"
        if s.col1 is None:
            inner = st.escape(s.col0)
            return f"{table}[@[{inner}]]" if st.needs_brackets(s.col0) else f"{table}[@{inner}]"
        return f"{table}[@[{st.escape(s.col0)}]:[{st.escape(s.col1)}]]"

    return tables(formula, decimal, fn)


_FILE_ITEMS = ("all", "headers", "data", "totals", "this_row")  # el orden en que los escribe Excel


def file_form(formula: str, decimal: str, home: str | None, known: set[str]) -> str:
    """Las referencias a tablas como las guarda Excel en el archivo: siempre con el nombre de la tabla y los
    especificadores en inglés. `[@Monto]` → `Tabla1[[#This Row],[Monto]]`, `Tabla1[#Totales]` → `Tabla1[#Totals]` y
    el nombre de la tabla escrito solo → `Tabla1[#Data]` (sus datos, lo mismo). `home` es la tabla donde está la
    fórmula; `known`, los nombres de las tablas del libro en mayúsculas. Sin tabla, la referencia es `#REF!`."""

    def fn(t: Token) -> str | None:
        if t.kind == "name":
            return f"{t.text}[#Data]" if t.text.upper() in known else None
        s = t.sref
        if s is None:
            return None
        table = s.table if s.table is not None else home
        if table is None:
            return "#REF!"
        specs = [f"[{st.ITEM_TEXT[False][k]}]" for k in _FILE_ITEMS if k in s.items]
        if s.col0 is not None:
            col = f"[{st.escape(s.col0)}]"
            specs.append(col if s.col1 is None else f"{col}:[{st.escape(s.col1)}]")
        if not specs:
            return f"{table}[#Data]"
        if len(specs) == 1 and (s.col0 is None or (s.col1 is None and not st.needs_brackets(s.col0))):
            return f"{table}{specs[0]}"  # Tabla1[Monto], Tabla1[#Totals]
        return f"{table}[{','.join(specs)}]"

    return tables(formula, decimal, fn)


def table_a1(geom: st.TableGeom, s: st.SRef | None, home_sheet: str | None, row: int | None) -> str:
    """Una referencia a la tabla como celdas (al convertirla en rango y al exportar): `$C$2:$C$10`, y «esta fila»
    como `$C5` (la fila relativa, como Excel). `s` None = el nombre de la tabla solo (sus datos); `home_sheet` None
    = siempre con el nombre de la hoja."""
    this = s is not None and "this_row" in s.items
    if this and row is None:
        return "#REF!"
    try:
        r0, c0, r1, c1 = st.data_area(geom) if s is None else st.area(geom, s, row if row is not None else -1)
    except XlError:
        return "#REF!"
    same = home_sheet is not None and home_sheet.casefold() == geom.sheet.casefold()
    return ref_text(
        Ref(None if same else geom.sheet, r0, c0, r1, c1, not this, True, not this, True, single=r0 == r1 and c0 == c1)
    )


def unstructure(
    formula: str,
    decimal: str,
    find: Callable[[str | None], st.TableGeom | None],
    home_sheet: str | None,
    row: int | None,
    only: str | None = None,
) -> str:
    """Las referencias a tablas como celdas. `find(nombre en mayúsculas)` da la tabla y `find(None)` la tabla donde
    está la fórmula. Con `only`, solo las de esa tabla; si no, una referencia a una tabla que no existe es #REF!."""

    def fn(t: Token) -> str | None:
        s = t.sref
        if s is None:
            geom = find(t.text.upper())  # un nombre escrito solo puede ser una tabla (o un nombre definido)
        else:
            geom = find(s.table.upper() if s.table else None)
            if geom is None:
                return None if only is not None else "#REF!"
        if geom is None or (only is not None and geom.name.casefold() != only.casefold()):
            return None
        return table_a1(geom, s, home_sheet, row)

    return tables(formula, decimal, fn)


def _keep_sheet_spelling(original: str, old: Ref, new: Ref) -> str:
    text = ref_text(new)
    if new.sheet is not None and new.sheet == old.sheet and "!" in original:
        return original[: original.rindex("!")] + text[text.rindex("!") :]
    return text


def _same_sheet(ref: Ref, home: str, target: str) -> bool:
    return (ref.sheet or home).casefold() == target.casefold()


def wrap(dr: int, dc: int) -> Adjust:
    """Mueve las partes relativas `dr` filas y `dc` columnas dando la vuelta a la hoja, como Excel con las fórmulas de
    la validación de datos y del formato condicional (desde A1, «la celda de arriba» es la de la última fila)."""

    def fn(ref: Ref) -> Ref | None:
        return replace(
            ref,
            r0=ref.r0 if ref.r0 is None or ref.ar0 else (ref.r0 + dr) % MAX_ROWS,
            r1=ref.r1 if ref.r1 is None or ref.ar1 else (ref.r1 + dr) % MAX_ROWS,
            c0=ref.c0 if ref.c0 is None or ref.ac0 else (ref.c0 + dc) % MAX_COLS,
            c1=ref.c1 if ref.c1 is None or ref.ac1 else (ref.c1 + dc) % MAX_COLS,
        )

    return fn


def shift(dr: int, dc: int) -> Adjust:
    """Copiar o rellenar: las partes relativas se mueven; las absolutas ($) no."""

    def fn(ref: Ref) -> Ref | None:
        r0 = ref.r0 if ref.r0 is None or ref.ar0 else ref.r0 + dr
        r1 = ref.r1 if ref.r1 is None or ref.ar1 else ref.r1 + dr
        c0 = ref.c0 if ref.c0 is None or ref.ac0 else ref.c0 + dc
        c1 = ref.c1 if ref.c1 is None or ref.ac1 else ref.c1 + dc
        for v, top in ((r0, MAX_ROWS), (r1, MAX_ROWS), (c0, MAX_COLS), (c1, MAX_COLS)):
            if v is not None and not 0 <= v < top:
                return None
        ar0, ar1, ac0, ac1 = ref.ar0, ref.ar1, ref.ac0, ref.ac1
        # Si el rango quedó al revés, Excel lo reordena y cada «$» viaja con su esquina (A1:$B$2 → B$2:$B3).
        if r0 is not None and r1 is not None and r0 > r1:
            r0, r1, ar0, ar1 = r1, r0, ar1, ar0
        if c0 is not None and c1 is not None and c0 > c1:
            c0, c1, ac0, ac1 = c1, c0, ac1, ac0
        return replace(ref, r0=r0, r1=r1, c0=c0, c1=c1, ar0=ar0, ar1=ar1, ac0=ac0, ac1=ac1)

    return fn


Band = tuple[int, int] | None  # columnas (o filas) donde se insertan o eliminan celdas; None = filas o columnas enteras


def _in_band(ref: Ref, axis: str, band: Band) -> bool:
    """Si la referencia cabe entera en las columnas (al mover filas) o filas (al mover columnas) que se desplazan.
    Al insertar o eliminar celdas, como en Excel, lo que queda fuera o a medias no cambia."""
    if band is None:
        return True
    a, b, top = (ref.c0, ref.c1, MAX_COLS) if axis == "row" else (ref.r0, ref.r1, MAX_ROWS)
    return band[0] <= (0 if a is None else a) and (top - 1 if b is None else b) <= band[1]


def insert(home: str, target: str, axis: str, at: int, n: int, band: Band = None) -> Adjust:
    """Insertar `n` filas o columnas en `at` de la hoja `target` (`home` = hoja de la fórmula). Con `band`, solo se
    insertan celdas en esas columnas (o filas) y las demás no se mueven."""
    top = MAX_ROWS if axis == "row" else MAX_COLS

    def fn(ref: Ref) -> Ref | None:
        if not _same_sheet(ref, home, target) or not _in_band(ref, axis, band):
            return ref
        a, b = (ref.r0, ref.r1) if axis == "row" else (ref.c0, ref.c1)
        if a is None or b is None:
            return ref  # columnas completas al insertar filas (o al revés): no cambian
        a2 = a + n if a >= at else a
        b2 = b + n if b >= at else b
        if b2 >= top:
            return None
        return replace(ref, r0=a2, r1=b2) if axis == "row" else replace(ref, c0=a2, c1=b2)

    return fn


def delete(home: str, target: str, axis: str, at: int, n: int, band: Band = None) -> Adjust:
    """Eliminar `n` filas o columnas desde `at`: lo que estaba solo ahí se vuelve #REF!; los rangos se encogen. Con
    `band`, solo se eliminan celdas de esas columnas (o filas)."""
    end = at + n - 1

    def fn(ref: Ref) -> Ref | None:
        if not _same_sheet(ref, home, target) or not _in_band(ref, axis, band):
            return ref
        a, b = (ref.r0, ref.r1) if axis == "row" else (ref.c0, ref.c1)
        if a is None or b is None:
            return ref
        if at <= a and b <= end:
            return None
        a2 = a if a < at else (at if a <= end else a - n)
        b2 = b - n if b > end else (at - 1 if b >= at else b)
        return replace(ref, r0=a2, r1=b2) if axis == "row" else replace(ref, c0=a2, c1=b2)

    return fn


def steps(home: str, target: str, axis: str, change: Steps) -> Adjust:
    """Insertar o eliminar filas (o columnas) enteras en varios lugares de la hoja `target` a la vez: lo mismo que
    `insert` o `delete` paso a paso."""
    top = MAX_ROWS if axis == "row" else MAX_COLS

    def fn(ref: Ref) -> Ref | None:
        if not _same_sheet(ref, home, target):
            return ref
        a, b = (ref.r0, ref.r1) if axis == "row" else (ref.c0, ref.c1)
        if a is None or b is None:
            return ref
        span = change.span(a, b)
        if span is None or span[1] >= top:
            return None
        return replace(ref, r0=span[0], r1=span[1]) if axis == "row" else replace(ref, c0=span[0], c1=span[1])

    return fn


def move(home: str, src_sheet: str, src: Rect, dst_sheet: str, dr: int, dc: int) -> Adjust:
    """Cortar y pegar: las referencias que quedan completas dentro del rango movido lo siguen."""

    def fn(ref: Ref) -> Ref | None:
        if not _same_sheet(ref, home, src_sheet) or None in (ref.r0, ref.c0, ref.r1, ref.c1):
            return ref
        assert ref.r0 is not None and ref.c0 is not None and ref.r1 is not None and ref.c1 is not None
        if not (src.contains(ref.r0, ref.c0) and src.contains(ref.r1, ref.c1)):
            return ref
        sheet = ref.sheet
        if dst_sheet.casefold() != src_sheet.casefold():
            sheet = None if dst_sheet.casefold() == home.casefold() else dst_sheet
        elif ref.sheet is None and home.casefold() != src_sheet.casefold():
            sheet = src_sheet
        return replace(ref, sheet=sheet, r0=ref.r0 + dr, r1=ref.r1 + dr, c0=ref.c0 + dc, c1=ref.c1 + dc)

    return fn


def rename_sheet(old: str, new: str) -> Adjust:
    def fn(ref: Ref) -> Ref | None:
        if ref.sheet is not None and ref.sheet.casefold() == old.casefold():
            return replace(ref, sheet=new)
        return ref

    return fn


def drop_sheet(home: str, name: str) -> Adjust:
    """La hoja se eliminó: sus referencias se vuelven #REF!."""

    def fn(ref: Ref) -> Ref | None:
        return None if _same_sheet(ref, home, name) else ref

    return fn


def relocate(src_sheet: str, dst_sheet: str, src: Rect, dr: int, dc: int) -> Adjust:
    """La propia fórmula se cortó y pegó: lo que apuntaba dentro del bloque movido lo sigue; lo demás sigue
    apuntando a las mismas celdas (si cambió de hoja, se escribe la hoja de origen), como en Excel."""
    same = src_sheet.casefold() == dst_sheet.casefold()

    def fn(ref: Ref) -> Ref | None:
        full = None not in (ref.r0, ref.c0, ref.r1, ref.c1)
        target = ref.sheet or src_sheet
        if full and target.casefold() == src_sheet.casefold():
            assert ref.r0 is not None and ref.c0 is not None and ref.r1 is not None and ref.c1 is not None
            if src.contains(ref.r0, ref.c0) and src.contains(ref.r1, ref.c1):
                sheet = None if ref.sheet is None else dst_sheet
                return replace(ref, sheet=sheet, r0=ref.r0 + dr, r1=ref.r1 + dr, c0=ref.c0 + dc, c1=ref.c1 + dc)
        if not same and ref.sheet is None:
            return replace(ref, sheet=src_sheet)
        return ref

    return fn
