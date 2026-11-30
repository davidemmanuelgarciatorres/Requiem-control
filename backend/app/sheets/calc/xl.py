"""Valores dentro del cálculo y las conversiones que hace Excel entre ellos.

Un valor es `float`, `str`, `bool`, `XlError` o `BLANK` (celda vacía). Los rangos son `Area`.
Reglas de Excel que se respetan aquí:
- en aritmética, el texto que parece número se convierte («3»+1 = 4); el que no, da #VALUE!; vacío = 0;
- al comparar, los números van antes que el texto y el texto antes que los lógicos; el texto se compara sin
  distinguir mayúsculas; dos números se comparan con 15 cifras significativas (0.1+0.2 = 0.3 es VERDADERO).
"""

import math
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from app.sheets import values as typed


class XlError(Exception):
    """Error de Excel. Se usa como valor y también se lanza para cortar el cálculo de una función."""

    __slots__ = ("code",)

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code

    def __eq__(self, other: object) -> bool:
        return isinstance(other, XlError) and other.code == self.code

    def __hash__(self) -> int:
        return hash(self.code)

    def __repr__(self) -> str:
        return self.code


class _Blank:
    _instance: "_Blank | None" = None

    def __new__(cls) -> "_Blank":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __repr__(self) -> str:
        return "BLANK"

    def __bool__(self) -> bool:
        return False


BLANK = _Blank()
Value = float | str | bool | XlError | _Blank

DIV0 = XlError("#DIV/0!")
VALUE = XlError("#VALUE!")
REF = XlError("#REF!")
NAME = XlError("#NAME?")
NUM = XlError("#NUM!")
NA = XlError("#N/A")


@dataclass
class Area:
    """Rango ya leído: solo guarda las celdas con algo (las demás son BLANK)."""

    sheet: str
    r0: int
    c0: int
    r1: int
    c1: int
    cells: dict[tuple[int, int], Value] = field(default_factory=dict)

    @property
    def rows(self) -> int:
        return self.r1 - self.r0 + 1

    @property
    def cols(self) -> int:
        return self.c1 - self.c0 + 1

    def get(self, i: int, j: int) -> Value:
        """Valor en la fila i y columna j del rango (desde 0)."""
        return self.cells.get((self.r0 + i, self.c0 + j), BLANK)

    def values(self) -> Iterator[Value]:
        """Valores no vacíos, por filas (como recorre Excel)."""
        for key in sorted(self.cells):
            yield self.cells[key]

    def used_rows(self) -> int:
        """Filas hasta la última con datos (para recorrer columnas completas sin leer un millón de vacías)."""
        return max((r for r, _ in self.cells), default=self.r0 - 1) - self.r0 + 1

    def used_cols(self) -> int:
        return max((c for _, c in self.cells), default=self.c0 - 1) - self.c0 + 1


def from_typed(v: dict[str, Any] | None) -> Value:
    """Valor guardado en la base ({"t": "n", "v": 1}) → valor del cálculo."""
    if not v:
        return BLANK
    t, x = v.get("t"), v.get("v")
    if t == "n":
        return float(x)  # type: ignore[arg-type]
    if t == "b":
        return bool(x)
    if t == "e":
        return XlError(str(x))
    return str(x)


def to_typed(v: Value) -> dict[str, Any] | None:
    """Resultado del cálculo → valor para guardar."""
    if isinstance(v, XlError):
        return {"t": "e", "v": v.code}
    if isinstance(v, bool):
        return {"t": "b", "v": v}
    if isinstance(v, float | int):
        f = float(v)
        if not math.isfinite(f):
            return {"t": "e", "v": "#NUM!"}
        return {"t": "n", "v": int(f) if f.is_integer() and abs(f) < 2**53 else f}
    if v is BLANK:
        return {"t": "n", "v": 0}  # =A1 con A1 vacía muestra 0, como Excel
    return {"t": "s", "v": str(v)}


def check(n: float) -> float:
    """Los resultados que no son números finitos son #NUM! en Excel."""
    if not math.isfinite(n):
        raise NUM
    return n


def to_number(v: Value, settings: dict[str, Any] | None = None) -> float:
    if isinstance(v, XlError):
        raise v
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, float | int):
        return float(v)
    if v is BLANK:
        return 0.0
    text = str(v).strip()
    if not text:
        raise VALUE
    s = settings or {}
    parsed = typed.parse_input(text, decimal=s.get("decimal", "."), dmy=s.get("dmy", True))
    if parsed.value and parsed.value.get("t") == "n":
        return float(parsed.value["v"])
    raise VALUE


def general(n: float, decimal: str = ".") -> str:
    """Número como texto (hasta 15 cifras significativas, igual que Excel al concatenar)."""
    if n == 0:
        return "0"
    text = f"{n:.15g}"
    if "e" in text:
        mantissa, exp = text.split("e")
        text = f"{mantissa}E{'+' if int(exp) >= 0 else '-'}{abs(int(exp)):02d}"
    return text.replace(".", decimal) if decimal != "." else text


def bool_text(b: bool, settings: dict[str, Any] | None = None) -> str:
    locale = (settings or {}).get("locale", "es-MX")
    if str(locale).startswith("es"):
        return "VERDADERO" if b else "FALSO"
    return "TRUE" if b else "FALSE"


def to_text(v: Value, settings: dict[str, Any] | None = None) -> str:
    if isinstance(v, XlError):
        raise v
    if isinstance(v, bool):
        return bool_text(v, settings)
    if isinstance(v, float | int):
        return general(float(v), (settings or {}).get("decimal", "."))
    if v is BLANK:
        return ""
    return str(v)


def to_bool(v: Value) -> bool:
    if isinstance(v, XlError):
        raise v
    if isinstance(v, bool):
        return v
    if isinstance(v, float | int):
        return v != 0
    if v is BLANK:
        return False
    word = str(v).strip().upper()
    if word in ("TRUE", "VERDADERO"):
        return True
    if word in ("FALSE", "FALSO"):
        return False
    raise VALUE


def _rank(v: Value) -> int:
    if isinstance(v, bool):
        return 2
    if isinstance(v, str):
        return 1
    return 0


def _r15(n: float) -> float:
    return float(f"{n:.15g}")


def compare(a: Value, b: Value) -> int:
    """-1, 0 o 1 con las reglas de Excel (una celda vacía se compara como 0, "" o FALSO según el otro lado)."""
    if isinstance(a, XlError):
        raise a
    if isinstance(b, XlError):
        raise b
    if a is BLANK and b is BLANK:
        return 0
    if a is BLANK:
        a = False if isinstance(b, bool) else "" if isinstance(b, str) else 0.0
    if b is BLANK:
        b = False if isinstance(a, bool) else "" if isinstance(a, str) else 0.0
    ra, rb = _rank(a), _rank(b)
    if ra != rb:
        return -1 if ra < rb else 1
    if isinstance(a, str) and isinstance(b, str):
        x, y = a.casefold(), b.casefold()
        return (x > y) - (x < y)
    if isinstance(a, bool) and isinstance(b, bool):
        return (a > b) - (a < b)
    fa, fb = _r15(float(a)), _r15(float(b))  # type: ignore[arg-type]
    return (fa > fb) - (fa < fb)


# ---- fechas (sistema de 1900 de Excel, con su 29 de febrero de 1900 que no existió)

_EPOCH = date(1899, 12, 30)


def date_serial(d: date) -> float:
    n = (d - _EPOCH).days
    return float(n - 1 if n <= 60 else n)  # del 1 de enero al 28 de febrero de 1900 Excel va un día atrás


def serial_ymd(n: float) -> tuple[int, int, int]:
    """Año, mes y día como los ve Excel: el 0 es el «0 de enero de 1900» y el 60 el 29 de febrero de 1900."""
    days = math.floor(n)
    if days < 0 or days > 2958465:  # 31/12/9999
        raise NUM
    if days == 0:
        return 1900, 1, 0
    if days == 60:
        return 1900, 2, 29
    d = _EPOCH + timedelta(days=days + 1 if days < 60 else days)
    return d.year, d.month, d.day


def serial_date(n: float) -> date:
    """Fecha real para hacer cuentas (sumar meses, días hábiles). Antes de marzo de 1900 se acerca a Excel."""
    days = math.floor(n)
    if days < 0 or days > 2958465:
        raise NUM
    if days <= 60:
        return date(1900, 1, 1) + timedelta(days=max(0, min(days, 59) - 1))
    return _EPOCH + timedelta(days=days)


def datetime_serial(dt: datetime) -> float:
    seconds = dt.hour * 3600 + dt.minute * 60 + dt.second + dt.microsecond / 1e6
    return date_serial(dt.date()) + seconds / 86400


def time_parts(n: float) -> tuple[int, int, int]:
    frac = n - math.floor(n)
    total = round(frac * 86400)
    if total >= 86400:
        total = 0
    return total // 3600, (total % 3600) // 60, total % 60
