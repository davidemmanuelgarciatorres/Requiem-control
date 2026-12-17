"""Formatos numéricos: códigos de Excel (los que guarda REQUIEM) ↔ estilos de número de ODS (`number:*-style`).

Se cubren números (decimales, miles, escala por mil, científico), porcentaje, moneda y texto fijo, fechas y horas
(día, mes con número o nombre, año, día de la semana, horas, minutos, segundos, AM/PM, horas acumuladas), texto (@),
secciones para negativos y cero, y colores básicos. Lo que no tiene equivalente (fracciones, eras, trimestres…) se
informa al importar y se deja con el formato automático.
"""

import re
from typing import Any
from xml.etree.ElementTree import Element
from xml.sax.saxutils import escape, quoteattr

from app.sheets.calc import numfmt

NS = {
    "number": "urn:oasis:names:tc:opendocument:xmlns:datastyle:1.0",
    "style": "urn:oasis:names:tc:opendocument:xmlns:style:1.0",
    "fo": "urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0",
    "loext": "urn:org:documentfoundation:names:experimental:office:xmlns:loext:1.0",
}
COLORS = {
    "black": "#000000",
    "blue": "#0000FF",
    "cyan": "#00FFFF",
    "green": "#00FF00",
    "magenta": "#FF00FF",
    "red": "#FF0000",
    "white": "#FFFFFF",
    "yellow": "#FFFF00",
}
_COLOR_NAMES = {v.lower(): k.capitalize() for k, v in COLORS.items()}
_COLOR_WORDS = {**{k: k for k in COLORS}, "negro": "black", "azul": "blue", "verde": "green", "rojo": "red"}
_COLOR_WORDS |= {"blanco": "white", "amarillo": "yellow"}


class Unsupported(ValueError):
    """El formato no tiene equivalente en el otro lado."""


def _q(name: str) -> str:
    prefix, _, local = name.partition(":")
    return f"{{{NS[prefix]}}}{local}"


# ---- Excel → ODS


def _number_element(pattern: str) -> str:
    exp = "E" in pattern.upper()
    scale = 0
    p = pattern
    while not exp and p.endswith(","):
        scale += 1
        p = p[:-1]
    mantissa = p.upper().split("E")[0]
    int_pat, _, dec_pat = mantissa.partition(".")
    decimals = sum(ch in "0#?" for ch in dec_pat)
    min_dec = dec_pat.count("0")
    min_int = int_pat.count("0")
    if exp:
        exp_digits = sum(ch in "0#" for ch in p.upper().split("E")[1])
        return (
            f'<number:scientific-number number:decimal-places="{decimals}" number:min-decimal-places="{min_dec}" '
            f'number:min-integer-digits="{min_int}" number:min-exponent-digits="{exp_digits}"/>'
        )
    attrs = (
        f'number:decimal-places="{decimals}" number:min-decimal-places="{min_dec}" '
        f'number:min-integer-digits="{min_int}"'
    )
    if "," in int_pat:
        attrs += ' number:grouping="true"'
    if scale:
        attrs += f' number:display-factor="{1000**scale}"'
    return f"<number:number {attrs}/>"


def _date_element(tok: str, prev: str, nxt: str) -> str:
    low = tok.lower()
    if low in ("am/pm", "a/p"):
        return "<number:am-pm/>"
    if low[0] == "d":
        if len(low) >= 4:
            return '<number:day-of-week number:style="long"/>'
        if len(low) == 3:
            return "<number:day-of-week/>"
        return '<number:day number:style="long"/>' if len(low) == 2 else "<number:day/>"
    if low[0] == "y":
        return '<number:year number:style="long"/>' if len(low) > 2 else "<number:year/>"
    if low[0] == "h":
        return '<number:hours number:style="long"/>' if len(low) >= 2 else "<number:hours/>"
    if low[0] == "s":
        return '<number:seconds number:style="long"/>' if len(low) >= 2 else "<number:seconds/>"
    if low[0] == "m":
        minutes = prev.startswith("h") or nxt.startswith("s")
        if minutes and len(low) <= 2:
            return '<number:minutes number:style="long"/>' if len(low) == 2 else "<number:minutes/>"
        if len(low) >= 4:
            return '<number:month number:textual="true" number:style="long"/>'
        if len(low) == 3:
            return '<number:month number:textual="true"/>'
        return '<number:month number:style="long"/>' if len(low) == 2 else "<number:month/>"
    raise Unsupported(tok)


def _section_style(section: str, name: str, maps: list[tuple[str, str]]) -> str:
    raw = section
    color = ""
    lowered = raw.lower()
    for word, key in _COLOR_WORDS.items():
        if f"[{word}]" in lowered:
            color = f'<style:text-properties fo:color="{COLORS[key]}"/>'
            break
    if "?/" in raw or "/?" in raw:
        raise Unsupported("fracción")
    elapsed = bool(re.search(r"\[h+\]", lowered))
    section = re.sub(r"\[([hH]+)\]", r"\1", section)  # [h]:mm (horas acumuladas): se marca en el estilo
    toks = numfmt.tokenize(section)
    kinds = {k for k, _ in toks}
    dates = [t for k, t in toks if k == "date"]
    if "text" in kinds:
        tag = "number:text-style"
    elif dates:
        only_time = all(
            t.lower()[0] in "hs" or t.lower() in ("am/pm", "a/p") or t.lower() in ("m", "mm") for t in dates
        )
        tag = "number:time-style" if only_time and not any(t.lower()[0] in "dy" for t in dates) else "number:date-style"
    elif "pct" in kinds:
        tag = "number:percentage-style"
    else:
        tag = "number:number-style"
    body: list[str] = [color] if color else []
    date_seq = [t.lower() for k, t in toks if k == "date"]
    di = 0
    for kind, text in toks:
        if kind == "lit":
            body.append(f"<number:text>{escape(text)}</number:text>")
        elif kind == "num":
            body.append(_number_element(text))
        elif kind == "pct":
            body.append("<number:text>%</number:text>")
        elif kind == "text":
            body.append("<number:text-content/>")
        elif kind == "date":
            prev = date_seq[di - 1] if di > 0 else ""
            nxt = date_seq[di + 1] if di + 1 < len(date_seq) else ""
            body.append(_date_element(text, prev, nxt))
            di += 1
    attrs = f"style:name={quoteattr(name)}"
    if tag == "number:time-style" and elapsed:
        attrs += ' number:truncate-on-overflow="false"'
    for cond, target in maps:
        body.append(f"<style:map style:condition={quoteattr(cond)} style:apply-style-name={quoteattr(target)}/>")
    return f"<{tag} {attrs}>{''.join(body)}</{tag}>"


def odf_number_styles(code: str, name: str) -> str | None:
    """Estilos de número de ODS para un código de Excel (el principal se llama `name`). None si no hay equivalente."""
    if not code or code.lower() == "general":
        return None
    try:
        sections = numfmt.split_sections(code)[:3]
        if len(sections) == 1:
            return _section_style(sections[0], name, [])
        pos = _section_style(sections[0], f"{name}P0", [])
        if len(sections) == 2:  # positivos y cero; negativos
            return pos + _section_style(sections[1], name, [("value()>=0", f"{name}P0")])
        neg = _section_style(sections[1], f"{name}P1", [])
        return pos + neg + _section_style(sections[2], name, [("value()>0", f"{name}P0"), ("value()<0", f"{name}P1")])
    except (Unsupported, IndexError, ValueError):
        return None


# ---- ODS → Excel


def _quote_literal(text: str, date_context: bool) -> str:
    if date_context and all(ch in " /-.:,()" for ch in text):
        return text
    if text in (" ", "-", "(", ")", "$"):
        return text
    return '"' + text.replace('"', "") + '"'


def _attr(el: Element, name: str, default: str | None = None) -> str | None:
    return el.get(_q(name), default)


def _number_code(el: Element) -> str:
    min_int = int(_attr(el, "number:min-integer-digits", "1") or 1)
    decimals = int(_attr(el, "number:decimal-places", "0") or 0)
    min_dec_raw = _attr(el, "number:min-decimal-places") or el.get(_q("loext:min-decimal-places"))
    min_dec = int(min_dec_raw) if min_dec_raw is not None else decimals
    grouping = _attr(el, "number:grouping") == "true"
    if grouping:  # «#,##0», «#,#00», «#,000», «0,000», «00,000»…
        if min_int > 4:
            int_part = "0" * (min_int - 3) + ",000"
        else:
            digits = "#" * (4 - min_int) + "0" * min_int
            int_part = digits[0] + "," + digits[1:]
    else:
        int_part = "0" * min_int if min_int else "#"
    dec_part = ("." + "0" * min_dec + "#" * max(decimals - min_dec, 0)) if decimals else ""
    factor = int(float(_attr(el, "number:display-factor", "1") or 1))
    scale = ""
    while factor >= 1000:
        scale += ","
        factor //= 1000
    return int_part + dec_part + scale


def _section_code(el: Element) -> str:
    kind = el.tag.rsplit("}", 1)[-1]
    if kind == "boolean-style":
        raise Unsupported("boolean")
    date_context = kind in ("date-style", "time-style")
    elapsed = kind == "time-style" and _attr(el, "number:truncate-on-overflow") == "false"
    out: list[str] = []
    for child in el:
        tag = child.tag.rsplit("}", 1)[-1]
        long = _attr(child, "number:style") == "long"
        if tag == "text-properties":
            color = (child.get(_q("fo:color")) or "").lower()
            if color in _COLOR_NAMES:
                out.insert(0, f"[{_COLOR_NAMES[color]}]")
        elif tag == "text":
            text = child.text or ""
            out.append("%" if kind == "percentage-style" and text == "%" else _quote_literal(text, date_context))
        elif tag == "number":
            out.append(_number_code(child))
        elif tag == "scientific-number":
            decimals = int(_attr(child, "number:decimal-places", "2") or 2)
            exp = int(_attr(child, "number:min-exponent-digits", "2") or 2)
            out.append("0" + ("." + "0" * decimals if decimals else "") + "E+" + "0" * exp)
        elif tag == "currency-symbol":
            out.append(_quote_literal(child.text or "", False))
        elif tag == "text-content":
            out.append("@")
        elif tag == "day":
            out.append("dd" if long else "d")
        elif tag == "day-of-week":
            out.append("dddd" if long else "ddd")
        elif tag == "month":
            textual = _attr(child, "number:textual") == "true"
            out.append(("mmmm" if long else "mmm") if textual else ("mm" if long else "m"))
        elif tag == "year":
            out.append("yyyy" if long else "yy")
        elif tag == "hours":
            hours = "hh" if long else "h"
            out.append(f"[{hours}]" if elapsed else hours)
            elapsed = False
        elif tag == "minutes":
            out.append("mm" if long else "m")
        elif tag == "seconds":
            places = int(_attr(child, "number:decimal-places", "0") or 0)
            out.append(("ss" if long else "s") + ("." + "0" * places if places else ""))
        elif tag == "am-pm":
            out.append("AM/PM")
        elif tag == "map":
            continue
        else:  # fracciones, eras, trimestres, semanas…
            raise Unsupported(tag)
    return "".join(out)


def _is_general(el: Element) -> bool:
    """El «Estándar» de LibreOffice (su formato General): un número sin decimales fijos ni nada más; lo usan sus
    estilos con nombre, como los «Excel Built-in …» de los estilos de celda."""
    children = list(el)
    return (
        el.tag == _q("number:number-style")
        and len(children) == 1
        and children[0].tag == _q("number:number")
        and children[0].get(_q("number:decimal-places")) is None
        and children[0].get(_q("number:grouping")) in (None, "false")
    )


def excel_code(name: str, styles: dict[str, Element]) -> str | None:
    """Código de Excel de un estilo de número de ODS (con sus secciones). None si no tiene equivalente."""
    el = styles.get(name)
    if el is None:
        return None
    if _is_general(el):
        return "General"
    main = _section_code(el)
    pos = neg = None
    for m in el.findall(_q("style:map")):
        cond = (m.get(_q("style:condition")) or "").replace(" ", "")
        target = styles.get(m.get(_q("style:apply-style-name")) or "")
        if target is None:
            continue
        if cond in ("value()>=0", "value()>0"):
            pos = _section_code(target)
        elif cond == "value()<0":
            neg = _section_code(target)
    if pos is not None and neg is not None:
        return f"{pos};{neg};{main}"
    if pos is not None:
        return f"{pos};{main}"
    return main or None


def styles_by_name(elements: list[Any]) -> dict[str, Element]:
    return {el.get(_q("style:name")): el for el in elements if el.get(_q("style:name"))}
