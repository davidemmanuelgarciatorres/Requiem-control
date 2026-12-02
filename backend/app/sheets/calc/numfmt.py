"""Formatos numéricos de Excel en el servidor (para la función TEXTO y, más adelante, para exportar).

Es la misma lógica que `frontend/src/features/spreadsheet/model/numfmt.ts`, con el redondeo de Excel (la mitad
hacia arriba sobre la representación decimal de 15 cifras). En español también se acepta «a» para el año
(TEXTO(A1;"dd/mm/aaaa")), como en Excel en español.
"""

import math
import re
from decimal import ROUND_HALF_UP, Decimal

from app.sheets.calc import xl

MONTHS = {
    "es": [
        "enero",
        "febrero",
        "marzo",
        "abril",
        "mayo",
        "junio",
        "julio",
        "agosto",
        "septiembre",
        "octubre",
        "noviembre",
        "diciembre",
    ],
    "en": [
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    ],
}
DAYS = {
    "es": ["domingo", "lunes", "martes", "miércoles", "jueves", "viernes", "sábado"],
    "en": ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"],
}


def fixed(x: float, decimals: int) -> str:
    """Como Excel: redondea la mitad hacia arriba sobre las 15 cifras que muestra (2.675 → 2.68)."""
    d = Decimal(f"{abs(x):.15g}").quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
    text = f"{d:f}"
    return text


def canonical_code(fmt: str) -> str:
    """Código escrito con coma decimal («#.##0,00», Excel en España) → código canónico («#,##0.00»)."""
    out, quoted, i = [], False, 0
    while i < len(fmt):
        ch = fmt[i]
        if ch == '"':
            quoted = not quoted
        elif ch == "\\" and i + 1 < len(fmt):
            out.append(fmt[i : i + 2])
            i += 2
            continue
        elif not quoted and ch in ".,":
            ch = "," if ch == "." else "."
        out.append(ch)
        i += 1
    return "".join(out)


def split_sections(fmt: str) -> list[str]:
    out, cur, quoted, i = [], "", False, 0
    while i < len(fmt):
        ch = fmt[i]
        if ch == '"':
            quoted = not quoted
        if ch == "\\" and i + 1 < len(fmt):
            cur += ch + fmt[i + 1]
            i += 2
            continue
        if ch == ";" and not quoted:
            out.append(cur)
            cur = ""
        else:
            cur += ch
        i += 1
    out.append(cur)
    return out


Tok = tuple[str, str]  # (clase, texto): lit, num, date, text, pct


def tokenize(section: str, spanish: bool = False) -> list[Tok]:
    toks: list[Tok] = []

    def lit(text: str) -> None:
        if toks and toks[-1][0] == "lit":
            toks[-1] = ("lit", toks[-1][1] + text)
        else:
            toks.append(("lit", text))

    i, n = 0, len(section)
    while i < n:
        ch = section[i]
        nxt = section[i + 1] if i + 1 < n else ""
        if ch == '"':
            end = section.find('"', i + 1)
            lit(section[i + 1 : end if end >= 0 else n])
            i = (end if end >= 0 else n) + 1
            continue
        if ch == "\\":
            lit(nxt)
            i += 2
            continue
        if ch in "_*":
            lit(" ")
            i += 2
            continue
        if ch == "[":
            end = section.find("]", i)
            i = (end if end >= 0 else n) + 1
            continue
        if ch == "@":
            toks.append(("text", "@"))
        elif ch == "%":
            toks.append(("pct", "%"))
        elif (
            ch in "0#?"
            or (ch in ".," and nxt and nxt in "0#?")
            or (ch in "Ee" and nxt and nxt in "+-" and any(t[0] == "num" for t in toks))
        ):
            run = ch
            if ch in "Ee":
                run += nxt
                i += 1
            while i + 1 < n and section[i + 1] in "0#?.,":
                i += 1
                run += section[i]
            if toks and toks[-1][0] == "num" and "E" not in toks[-1][1].upper():
                toks[-1] = ("num", toks[-1][1] + run)
            else:
                toks.append(("num", run))
        elif section[i : i + 5].upper() == "AM/PM":
            toks.append(("date", "AM/PM"))
            i += 5
            continue
        elif section[i : i + 3].lower() == "a/p":
            toks.append(("date", "A/P"))
            i += 3
            continue
        elif ch.lower() in "dmyhs" or (spanish and ch.lower() == "a"):
            run = ch
            while i + 1 < n and section[i + 1].lower() == ch.lower():
                i += 1
                run += section[i]
            run = run.lower().replace("a", "y")
            toks.append(("date", run))
        else:
            lit(ch)
        i += 1
    return toks


def date_kind(fmt: str | None) -> str | None:
    """¿El formato muestra una fecha? "date", "datetime", "time" o None (número). Para exportar valores con tipo."""
    if not fmt or fmt.lower() == "general":
        return None
    section = re.sub(r"\[([hHmMsS]+)\]", r"\1", split_sections(fmt)[0])  # [h]:mm (horas acumuladas)
    toks = [t.lower() for k, t in tokenize(section) if k == "date"]
    has_date = has_time = False
    for i, t in enumerate(toks):
        prev, nxt = (toks[i - 1] if i else ""), (toks[i + 1] if i + 1 < len(toks) else "")
        if t[0] in "dy":
            has_date = True
        elif t[0] in "hs" or t in ("am/pm", "a/p"):
            has_time = True
        elif t[0] == "m":  # minutos junto a horas o segundos; si no, mes
            if len(t) <= 2 and (prev.startswith("h") or nxt.startswith("s")):
                has_time = True
            else:
                has_date = True
    if has_date:
        return "datetime" if has_time else "date"
    return "time" if has_time else None


def _group(int_part: str, sep: str) -> str:
    return re.sub(r"\B(?=(\d{3})+(?!\d))", sep, int_part)


def render_number(n: float, pattern: str, decimal: str) -> str:
    thousands = "." if decimal == "," else ","
    p, value = pattern, n
    exp_match = re.search(r"E([+-])([0#]+)$", p, re.I)
    while p.endswith(",") and not exp_match:
        value /= 1000
        p = p[:-1]
    mantissa = p[: exp_match.start()] if exp_match else p
    int_pat, _, dec_pat = mantissa.partition(".")
    decimals = len(re.sub(r"[^0#?]", "", dec_pat))
    min_int = int_pat.count("0")
    grouping = "," in int_pat
    exponent = 0
    if exp_match:
        exponent = 0 if value == 0 else math.floor(math.log10(abs(value)))
        value /= 10**exponent
    text = fixed(value, decimals)
    if dec_pat and "#" in dec_pat:
        required = dec_pat.count("0")
        whole, _, frac = text.partition(".")
        while len(frac) > required and frac.endswith("0"):
            frac = frac[:-1]
        text = f"{whole}.{frac}" if frac else whole
    ip, has_dec, dp = text.partition(".")
    if ip == "0" and min_int == 0:
        ip = ""
    ip = ip.zfill(min_int) if min_int else ip
    if grouping:
        ip = _group(ip, thousands)
    out = f"{ip}{decimal}{dp}" if has_dec else ip
    if exp_match:
        digits = len(exp_match.group(2))
        sign = "-" if exponent < 0 else ("+" if exp_match.group(1) == "+" else "")
        out += f"E{sign}{str(abs(exponent)).zfill(digits)}"
    return out


def render_date(serial: float, toks: list[Tok], lang: str) -> str:
    y, m, d = xl.serial_ymd(serial)
    weekday = (math.floor(serial) + 6) % 7  # 0 = domingo, como el calendario de Excel
    hh, mi, ss = xl.time_parts(serial)
    ampm = any(t == ("date", "AM/PM") or t == ("date", "A/P") for t in toks)
    date_toks = [t[1] for t in toks if t[0] == "date"]
    month = MONTHS[lang][m - 1]
    day = DAYS[lang][weekday]
    out, pos = "", 0
    for kind, k in toks:
        if kind == "lit":
            out += k
            continue
        if kind != "date":
            continue
        before = date_toks[pos - 1] if pos > 0 else ""
        after = date_toks[pos + 1] if pos + 1 < len(date_toks) else ""
        pos += 1
        minute = k in ("m", "mm") and (before.startswith("h") or after.startswith("s"))
        if k in ("yyyy", "yyy"):
            out += str(y)
        elif k.startswith("y"):
            out += f"{y % 100:02d}"
        elif minute:
            out += f"{mi:02d}" if k == "mm" else str(mi)
        elif k == "mmmmm":
            out += month[0].upper()
        elif k == "mmmm":
            out += month
        elif k == "mmm":
            out += month[:3]
        elif k == "mm":
            out += f"{m:02d}"
        elif k == "m":
            out += str(m)
        elif k == "dddd":
            out += day
        elif k == "ddd":
            out += day[:3]
        elif k == "dd":
            out += f"{d:02d}"
        elif k == "d":
            out += str(d)
        elif k.startswith("h"):
            h = (hh + 11) % 12 + 1 if ampm else hh
            out += f"{h:02d}" if k == "hh" else str(h)
        elif k.startswith("s"):
            out += f"{ss:02d}" if k == "ss" else str(ss)
        elif k == "AM/PM":
            out += "AM" if hh < 12 else "PM"
        elif k == "A/P":
            out += "A" if hh < 12 else "P"
    return out


def format_number(n: float, fmt: str, locale: str = "es-MX", decimal: str = ".") -> str:
    """Número con un código de formato de Excel."""
    lang = "en" if locale.startswith("en") else "es"
    if not fmt or fmt.lower() == "general":
        return xl.general(n, decimal)
    sections = split_sections(fmt)
    section, absolute = sections[0], False
    if n < 0 and len(sections) >= 2 and sections[1]:
        section, absolute = sections[1], True
    elif n == 0 and len(sections) >= 3 and sections[2]:
        section = sections[2]
    toks = tokenize(section, spanish=lang == "es")
    if any(t[0] == "date" for t in toks):
        if n < 0:
            raise xl.VALUE
        return render_date(n, toks, lang)
    value = (abs(n) if absolute else n) * 100 ** sum(1 for t in toks if t[0] == "pct")
    pattern = "".join(t[1] for t in toks if t[0] == "num")
    if not pattern:
        return "".join(t[1] if t[0] == "lit" else "%" if t[0] == "pct" else "" for t in toks)
    number_text = render_number(abs(value), pattern, decimal)
    out, placed = "", False
    for kind, text in toks:
        if kind == "lit":
            out += text
        elif kind == "pct":
            out += "%"
        elif kind == "num" and not placed:
            out += number_text
            placed = True
    return f"-{out}" if value < 0 and re.search(r"[1-9]", number_text) else out


def format_text(s: str, fmt: str) -> str:
    sections = split_sections(fmt)
    section = sections[3] if len(sections) >= 4 else next((x for x in sections if "@" in x), None)
    if section is None:
        return s
    return "".join(t[1] if t[0] == "lit" else s if t[0] == "text" else "" for t in tokenize(section))
