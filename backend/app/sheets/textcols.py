"""Texto en columnas: partir el texto de una celda por separadores o en posiciones fijas, como Excel.

`frontend/src/features/spreadsheet/model/textcols.ts` repite esta lógica para la vista previa del cuadro.
"""

import itertools

MAX_PIECES = 512  # columnas que puede dar una celda


def split_delimited(text: str, delims: str, consecutive: bool = False, qualifier: str = '"') -> list[str]:
    """Parte por cualquiera de los caracteres de `delims`. Lo que va entre calificadores (`"Pérez, Ana"`) no se parte
    y un calificador doble adentro es uno literal. Con `consecutive`, varios separadores seguidos cuentan como uno."""
    out: list[str] = []
    piece: list[str] = []
    quoted = False  # dentro de los calificadores
    opened = False  # esta pieza ya usó calificadores (aunque haya quedado vacía)
    i = 0
    while i < len(text):
        ch = text[i]
        if quoted:
            if ch == qualifier:
                if text[i + 1 : i + 2] == qualifier:
                    piece.append(ch)
                    i += 1
                else:
                    quoted = False
            else:
                piece.append(ch)
        elif qualifier and ch == qualifier and not piece and not opened:
            quoted = opened = True
        elif ch in delims:
            if not consecutive or piece or opened:
                out.append("".join(piece))
            piece, opened = [], False
        else:
            piece.append(ch)
        i += 1
    if piece or opened or not consecutive or not out:
        out.append("".join(piece))
    return out


def split_fixed(text: str, breaks: list[int]) -> list[str]:
    """Parte en las posiciones de `breaks` (caracteres desde el principio), sin los espacios de los lados."""
    cuts = [0, *sorted({b for b in breaks if 0 < b < len(text)}), len(text)]
    return [text[a:b].strip() for a, b in itertools.pairwise(cuts)]
