"""Direcciones de celdas (A1), columnas y rectángulos. Filas y columnas empiezan en 0 internamente."""

import re
from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import accumulate

MAX_ROWS = 1_048_576  # mismos límites que Excel
MAX_COLS = 16_384
_A1 = re.compile(r"^\$?([A-Za-z]{1,3})\$?([0-9]{1,7})$")


def col_letters(col: int) -> str:
    """0 → A, 25 → Z, 26 → AA."""
    if not 0 <= col < MAX_COLS:
        raise ValueError("columna fuera de rango")
    out = ""
    n = col + 1
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def col_index(letters: str) -> int:
    """A → 0, Z → 25, AA → 26."""
    n = 0
    for ch in letters.upper():
        if not "A" <= ch <= "Z":
            raise ValueError("columna inválida")
        n = n * 26 + (ord(ch) - 64)
    if not 1 <= n <= MAX_COLS:
        raise ValueError("columna fuera de rango")
    return n - 1


def a1(row: int, col: int) -> str:
    return f"{col_letters(col)}{row + 1}"


def parse_a1(text: str) -> tuple[int, int]:
    m = _A1.match(text.strip())
    if not m:
        raise ValueError("dirección inválida")
    row = int(m.group(2)) - 1
    if not 0 <= row < MAX_ROWS:
        raise ValueError("fila fuera de rango")
    return row, col_index(m.group(1))


@dataclass(frozen=True)
class Rect:
    """Rectángulo de celdas, inclusivo en ambos extremos y siempre normalizado."""

    r0: int
    c0: int
    r1: int
    c1: int

    @staticmethod
    def of(r0: int, c0: int, r1: int, c1: int) -> "Rect":
        top, bottom = sorted((r0, r1))
        left, right = sorted((c0, c1))
        if top < 0 or left < 0 or bottom >= MAX_ROWS or right >= MAX_COLS:
            raise ValueError("rango fuera de los límites")
        return Rect(top, left, bottom, right)

    @staticmethod
    def from_list(v: list[int]) -> "Rect":
        if len(v) != 4:
            raise ValueError("un rango son 4 números: fila inicial, columna inicial, fila final, columna final")
        return Rect.of(*v)

    def to_list(self) -> list[int]:
        return [self.r0, self.c0, self.r1, self.c1]

    @property
    def rows(self) -> int:
        return self.r1 - self.r0 + 1

    @property
    def cols(self) -> int:
        return self.c1 - self.c0 + 1

    @property
    def area(self) -> int:
        return self.rows * self.cols

    def contains(self, row: int, col: int) -> bool:
        return self.r0 <= row <= self.r1 and self.c0 <= col <= self.c1

    def intersects(self, other: "Rect") -> bool:
        return not (other.r0 > self.r1 or other.r1 < self.r0 or other.c0 > self.c1 or other.c1 < self.c0)

    def cells(self) -> Iterator[tuple[int, int]]:
        for r in range(self.r0, self.r1 + 1):
            for c in range(self.c0, self.c1 + 1):
                yield r, c

    def label(self) -> str:
        start = a1(self.r0, self.c0)
        return start if self.area == 1 else f"{start}:{a1(self.r1, self.c1)}"


class Steps:
    """Insertar (o eliminar) filas o columnas en varios lugares a la vez. `steps`: (posición, cuántas), en índices de
    antes del cambio; al eliminar, los tramos no se encimen. El resultado es el mismo que hacerlo paso a paso de abajo
    hacia arriba (o de derecha a izquierda), pero cada índice se calcula de una vez (Subtotal inserta o quita cientos
    de filas sueltas)."""

    def __init__(self, steps: list[tuple[int, int]], insert: bool) -> None:
        merged: dict[int, int] = {}
        for at, count in steps:
            if at < 0 or count < 1:
                raise ValueError("paso inválido")
            if not insert and at in merged:
                raise ValueError("tramos encimados")
            merged[at] = merged.get(at, 0) + count
        self.insert = insert
        self.ats = sorted(merged)
        self.counts = [merged[a] for a in self.ats]
        self.before = list(accumulate(self.counts, initial=0))  # cuántas hay antes de cada tramo
        if not insert and any(a + n > b for a, n, b in zip(self.ats, self.counts, self.ats[1:], strict=False)):
            raise ValueError("tramos encimados")
        self.total = self.before[-1]

    def _upto(self, i: int) -> int:
        """Insertadas en posiciones ≤ i, o eliminadas con índice < i."""
        if self.insert:
            return self.before[bisect_right(self.ats, i)]
        k = bisect_right(self.ats, i - 1)
        return 0 if k == 0 else self.before[k - 1] + min(self.counts[k - 1], i - self.ats[k - 1])

    def deleted(self, i: int) -> bool:
        if self.insert:
            return False
        k = bisect_right(self.ats, i)
        return k > 0 and i < self.ats[k - 1] + self.counts[k - 1]

    def index(self, i: int) -> int | None:
        """Dónde queda la fila (o columna) `i` (None si se eliminó)."""
        if self.deleted(i):
            return None
        return i + self._upto(i) if self.insert else i - self._upto(i)

    def start(self, i: int) -> int:
        """Como `index`, pero una eliminada queda en la siguiente que sigue (como el inicio de un rango)."""
        return i + self._upto(i) if self.insert else i - self._upto(i)

    def span(self, a: int, b: int) -> tuple[int, int] | None:
        """El tramo [a, b] después del cambio (crece si se inserta dentro; None si se eliminó entero)."""
        if self.insert:
            return (a + self._upto(a), b + self._upto(b))
        a2, b2 = a - self._upto(a), b - self._upto(b + 1)
        return (a2, b2) if b2 >= a2 else None

    def undo(self) -> list[tuple[int, int]]:
        """Los pasos que lo deshacen (de abajo hacia arriba, en índices de después del cambio): eliminar lo insertado o
        volver a insertar lo eliminado."""
        sign = 1 if self.insert else -1
        pairs = list(enumerate(zip(self.ats, self.counts, strict=True)))
        return [(a + sign * self.before[k], n) for k, (a, n) in reversed(pairs)]
