"""Ajuste de referencias, como hacen Excel y Google Sheets.

Se trabaja sobre las piezas del texto: solo cambian las referencias; los nombres de funciones, los textos y los
espacios quedan exactamente como los escribió la persona. Una referencia que deja de existir se vuelve `#REF!`.
"""

from collections.abc import Callable
from dataclasses import replace

from app.sheets.calc.lexer import Ref, is_formula, ref_text, tokenize
from app.sheets.refs import MAX_COLS, MAX_ROWS, Rect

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
