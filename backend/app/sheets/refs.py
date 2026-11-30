"""Direcciones de celdas (A1), columnas y rectángulos. Filas y columnas empiezan en 0 internamente."""

import re
from collections.abc import Iterator
from dataclasses import dataclass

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
