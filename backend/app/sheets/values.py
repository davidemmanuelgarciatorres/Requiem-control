"""Interpretar lo que una persona escribe en una celda, como lo hacen Excel y Google Sheets.

Devuelve el valor con su tipo y, si el texto lo sugiere, un formato numérico automático
(«$1,200.50» → número 1200.5 con formato de moneda; «15%» → 0.15 con formato de porcentaje).

Valores: {"t": "n", "v": número} · {"t": "s", "v": texto} · {"t": "b", "v": lógico} · {"t": "e", "v": "#N/A"}.
Las fórmulas («=…») no se interpretan aquí: su valor lo calcula el motor de cálculo.
"""

import math
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

EXCEL_EPOCH = date(1899, 12, 30)  # serial 1 = 1900-01-01 en Excel (desde marzo de 1900 coincide exactamente)
ERRORS = frozenset({"#NULL!", "#DIV/0!", "#VALUE!", "#REF!", "#NAME?", "#NUM!", "#N/A", "#SPILL!", "#CALC!"})
TRUE_WORDS = frozenset({"TRUE", "VERDADERO"})
FALSE_WORDS = frozenset({"FALSE", "FALSO"})
MAX_INPUT = 32_767  # mismo máximo de caracteres por celda que Excel

_TIME = r"(?P<h>\d{1,2}):(?P<mi>\d{2})(?::(?P<s>\d{2}))?\s*(?P<ap>[ap]\.?\s?m\.?)?"
_DMY = re.compile(rf"^(?P<a>\d{{1,2}})[/-](?P<b>\d{{1,2}})[/-](?P<y>\d{{2}}|\d{{4}})(?:\s+{_TIME})?$", re.I)
_ISO = re.compile(rf"^(?P<y>\d{{4}})-(?P<b>\d{{1,2}})-(?P<a>\d{{1,2}})(?:[T\s]+{_TIME})?$", re.I)
_TIME_ONLY = re.compile(rf"^{_TIME}$", re.I)


@dataclass(frozen=True)
class Parsed:
    value: dict[str, Any] | None
    numfmt: str | None = None
    formula: bool = False


def is_formula(raw: str | None) -> bool:
    return bool(raw) and raw is not None and raw.startswith("=") and len(raw) > 1


def _number_pattern(decimal: str) -> re.Pattern[str]:
    thousands = r"," if decimal == "." else r"[.\s]"
    dec = re.escape(decimal)
    return re.compile(
        rf"^(?P<sign>[-+])?\s*(?P<cur>\$|MX\$|US\$)?\s*(?P<sign2>-)?"
        rf"(?P<int>\d{{1,3}}(?:{thousands}\d{{3}})+|\d+)?(?:{dec}(?P<frac>\d+))?"
        rf"(?:[eE](?P<exp>[+-]?\d+))?\s*(?P<pct>%)?$"
    )


_NUMBER = {".": _number_pattern("."), ",": _number_pattern(",")}


def _clean_number(v: float) -> float | int:
    return int(v) if v.is_integer() and abs(v) < 2**53 else v


def _parse_number(text: str, decimal: str) -> Parsed | None:
    neg_paren = text.startswith("(") and text.endswith(")")
    body = text[1:-1].strip() if neg_paren else text
    m = _NUMBER[decimal].match(body)
    if not m or (m.group("int") is None and m.group("frac") is None):
        return None
    digits = (m.group("int") or "0").replace(",", "").replace(".", "").replace(" ", "")
    frac = m.group("frac") or ""
    try:
        v = float(f"{digits}.{frac}" if frac else digits)
        if m.group("exp"):
            v *= 10 ** int(m.group("exp"))
    except (ValueError, OverflowError):
        return None
    if not math.isfinite(v):
        return None
    negative = neg_paren or m.group("sign") == "-" or m.group("sign2") == "-"
    if negative:
        v = -v
    places = "0" * len(frac)
    numfmt = None
    if m.group("pct"):
        v /= 100
        numfmt = f"0.{places}%" if places else "0%"
    elif m.group("cur"):
        numfmt = f"$#,##0.{places}" if places else "$#,##0"
    elif m.group("exp"):
        numfmt = "0.00E+00"
    elif m.group("int") and len(m.group("int")) > len(digits):  # escribió separadores de miles
        numfmt = f"#,##0.{places}" if places else "#,##0"
    return Parsed({"t": "n", "v": _clean_number(v)}, numfmt)


def _time_fraction(m: re.Match[str]) -> float | None:
    if m.group("h") is None:
        return 0.0
    h, mi, s = int(m.group("h")), int(m.group("mi")), int(m.group("s") or 0)
    ap = (m.group("ap") or "").lower().replace(".", "").replace(" ", "")
    if ap:
        if not 1 <= h <= 12:
            return None
        h = (h % 12) + (12 if ap == "pm" else 0)
    if h > 23 or mi > 59 or s > 59:
        return None
    return (h * 3600 + mi * 60 + s) / 86400


def _year(y: str) -> int:
    n = int(y)
    if len(y) == 2:  # regla de Excel: 00–29 → 2000s, 30–99 → 1900s
        return 2000 + n if n < 30 else 1900 + n
    return n


def _parse_date(text: str, dmy: bool) -> Parsed | None:
    iso = _ISO.match(text)
    m = iso or _DMY.match(text)
    if not m:
        return None
    a, b = int(m.group("a")), int(m.group("b"))
    day, month = (a, b) if (dmy or iso) else (b, a)
    try:
        d = date(_year(m.group("y")), month, day)
    except ValueError:
        return None
    frac = _time_fraction(m)
    if frac is None or d < date(1900, 3, 1):
        return None
    serial = (d - EXCEL_EPOCH).days + frac
    order = "dd/mm/yyyy" if dmy else "mm/dd/yyyy"
    if iso:
        order = "yyyy-mm-dd"
    has_time = m.group("h") is not None
    return Parsed({"t": "n", "v": _clean_number(serial)}, f"{order} hh:mm" if has_time else order)


def _parse_time(text: str) -> Parsed | None:
    m = _TIME_ONLY.match(text)
    if not m:
        return None
    frac = _time_fraction(m)
    if frac is None:
        return None
    return Parsed({"t": "n", "v": _clean_number(frac)}, "hh:mm:ss" if m.group("s") else "hh:mm")


def parse_input(raw: str | None, *, decimal: str = ".", dmy: bool = True) -> Parsed:
    """Interpreta una entrada. `decimal` es el separador decimal del libro; `dmy` el orden día/mes de las fechas."""
    if raw is None or raw == "":
        return Parsed(None)
    if raw.startswith("'"):  # el apóstrofo inicial obliga a guardar texto, como en Excel
        return Parsed({"t": "s", "v": raw[1:]})
    if is_formula(raw):
        return Parsed(None, formula=True)
    text = raw.strip()
    upper = text.upper()
    if upper in TRUE_WORDS:
        return Parsed({"t": "b", "v": True})
    if upper in FALSE_WORDS:
        return Parsed({"t": "b", "v": False})
    if upper in ERRORS:
        return Parsed({"t": "e", "v": upper})
    if text and (text[0].isdigit() or text[0] in "-+$(.,M U"):
        got = _parse_date(text, dmy) or _parse_time(text) or _parse_number(text, decimal)
        if got is not None:
            return got
    return Parsed({"t": "s", "v": raw})


def value_to_input(value: dict[str, Any] | None, *, decimal: str = ".", dmy: bool = True) -> str | None:
    """Texto que, escrito en una celda, vuelve a dar exactamente `value` (para «pegar solo valores»)."""
    if value is None:
        return None
    t, v = value.get("t"), value.get("v")
    if t == "b":
        return "TRUE" if v else "FALSE"
    if t == "e":
        return str(v)
    if t == "n":
        n = float(v or 0)
        text = str(int(n)) if n.is_integer() and abs(n) < 2**53 else repr(n)
        return text.replace(".", decimal) if decimal != "." else text
    raw = str(v)
    parsed = parse_input(raw, decimal=decimal, dmy=dmy)
    return raw if parsed.value == {"t": "s", "v": raw} and not parsed.formula else f"'{raw}"


def serial_to_datetime(serial: float) -> datetime:
    """Inverso de las fechas de Excel (para exportar y para funciones de fecha)."""
    days = math.floor(serial)
    seconds = round((serial - days) * 86400)
    return datetime(1899, 12, 30) + timedelta(days=days, seconds=seconds)
