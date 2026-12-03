"""El texto que se ve en una celda (como lo dibuja la hoja): lo usan exportar (CSV, HTML, ODS…) y buscar."""

from typing import Any

from app.sheets.calc import numfmt, xl


def display(value: dict[str, Any] | None, nf: str | None, settings: dict[str, Any]) -> str:
    """El texto que se ve en la celda (como lo dibuja la hoja)."""
    if value is None:
        return ""
    t, v = value.get("t"), value.get("v")
    if t == "n":
        try:
            return numfmt.format_number(float(v or 0), nf or "General", settings["locale"], settings["decimal"])
        except (xl.XlError, ValueError, OverflowError):
            return xl.general(float(v or 0), settings["decimal"])
    if t == "b":
        return xl.bool_text(bool(v), settings)
    if t == "e":
        return str(v)
    text = str(v if v is not None else "")
    return numfmt.format_text(text, nf) if nf else text
