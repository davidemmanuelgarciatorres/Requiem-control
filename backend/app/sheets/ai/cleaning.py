"""Limpiar datos: propuestas de arreglo que se aceptan una por una. Ninguna se aplica sola."""

import re
from collections import Counter
from typing import Any

from app.sheets import cleanup, values
from app.sheets.ai.insights import duplicates
from app.sheets.ai.table import Column, TableData

MAX_SAMPLES = 5
MAX_CHANGES = 20_000
MAX_SHARED = 200  # valores distintos que se le muestran al modelo, solo con permiso expreso


def _key(shown: str) -> str:
    """Dos escrituras del mismo valor: «Norte», «norte », «NORTE.» y «Nórte» (nunca se juntan códigos con números)."""
    import unicodedata

    plain = unicodedata.normalize("NFD", cleanup.trim(cleanup.strip_nonprinting(shown)).casefold())
    return "".join(ch for ch in plain if not unicodedata.combining(ch)).rstrip(" .")


def variants(col: Column) -> dict[str, str]:
    """Escritura → la que más se usa, para los valores escritos de varias formas."""
    groups: dict[str, Counter[str]] = {}
    for x in col.items:
        if x.value["t"] == "s" and x.shown and len(x.shown) <= 80 and not re.search(r"\d", x.shown):
            clean = cleanup.trim(cleanup.strip_nonprinting(x.shown))
            groups.setdefault(_key(x.shown), Counter())[clean] += 1
    out: dict[str, str] = {}
    for key, forms in groups.items():
        if key and len(forms) > 1:
            best = max(forms, key=lambda f: (forms[f], f != f.upper() and f != f.lower(), f != key))
            out |= {f: best for f in forms if f != best}
    return out


def _changes(t: TableData, col: Column, mapping: dict[str, str]) -> list[dict[str, Any]]:
    out = []
    for x in col.items:
        if x.value["t"] != "s" or values.is_formula(x.raw or ""):
            continue
        new = mapping.get(cleanup.trim(cleanup.strip_nonprinting(x.shown)))
        if new is not None:
            raw = values.value_to_input({"t": "s", "v": new}, decimal=t.decimal, dmy=bool(t.settings["dmy"]))
            out.append({"r": x.r, "c": col.c, "input": raw})
    return out


def merge_item(
    t: TableData, col: Column, mapping: dict[str, str], spanish: bool, *, source: str = "rules"
) -> dict[str, Any] | None:
    cells = _changes(t, col, mapping)
    if not cells or len(cells) > MAX_CHANGES:
        return None
    pairs = list(mapping.items())
    return {
        "id": f"merge-{col.letter}" + ("-ai" if source == "ai" else ""),
        "source": source,
        "count": len(cells),
        "text": f"Unificar «{col.name}»: {len(cells)} celdas" if spanish else f"Unify «{col.name}»: {len(cells)} cells",
        "samples": [{"before": a, "after": b} for a, b in pairs[:MAX_SAMPLES]],
        "ops": [{"type": "set_cells", "sheet": str(t.sheet.id), "cells": cells}],
    }


_FIX_WORDS = {
    "trim": ("Quitar espacios de más: {n} celdas", "Remove extra spaces: {n} cells"),
    "nonprinting": ("Quitar caracteres invisibles: {n} celdas", "Remove invisible characters: {n} cells"),
    "numbers": (
        "Convertir en números los escritos como texto: {n} celdas",
        "Turn text numbers into numbers: {n} cells",
    ),
}


def propose(t: TableData, spanish: bool) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    sheet = str(t.sheet.id)
    body = [t.r0, t.region.c0, t.r1, t.region.c1]
    for fix in cleanup.FIXES:
        n = 0
        samples: list[dict[str, str]] = []
        for col in t.columns:
            for x in col.items:
                new = cleanup.fixed_input(x.raw, (fix,), decimal=t.decimal, dmy=bool(t.settings["dmy"]))
                if new is None:
                    continue
                n += 1
                if len(samples) < MAX_SAMPLES:
                    samples.append({"before": x.shown, "after": new.removeprefix("'")})
        if n:
            out.append(
                {
                    "id": fix,
                    "source": "rules",
                    "count": n,
                    "text": _FIX_WORDS[fix][0 if spanish else 1].format(n=n),
                    "samples": samples,
                    "ops": [{"type": "clean_text", "sheet": sheet, "ranges": [body], "fixes": [fix]}],
                }
            )
    for col in t.of("text"):
        item = merge_item(t, col, variants(col), spanish)
        if item:
            out.append(item)
    n = duplicates(t)
    if n:
        whole = [t.region.r0, t.region.c0, t.region.r1, t.region.c1]
        columns = list(range(t.region.c0, t.region.c1 + 1))
        out.append(
            {
                "id": "duplicates",
                "source": "rules",
                "count": n,
                "text": f"Quitar filas repetidas: {n}" if spanish else f"Remove repeated rows: {n}",
                "samples": [],
                "ops": [
                    {
                        "type": "remove_duplicates",
                        "sheet": sheet,
                        "range": whole,
                        "columns": columns,
                        "header": t.header,
                    }
                ],
            }
        )
    return out


def sharable(t: TableData) -> list[Column]:
    """Las columnas de categorías cuyos valores podría revisar un modelo (si la persona lo permite)."""
    return [c for c in t.of("text") if 2 <= len(c.counts) <= MAX_SHARED and len(c.counts) < len(c.items)]


def checked_merge(col: Column, groups: Any) -> dict[str, str]:
    """Las agrupaciones que propone el modelo, solo entre valores que de verdad están en la columna."""
    known = {cleanup.trim(cleanup.strip_nonprinting(x.shown)) for x in col.items if x.shown}
    out: dict[str, str] = {}
    for g in groups if isinstance(groups, list) else []:
        to = g.get("to") if isinstance(g, dict) else None
        if to not in known:
            continue
        for value in g.get("from") or []:
            if (
                isinstance(value, str)
                and value in known
                and value != to
                and value not in out.values()
                and to not in out
            ):
                out[value] = str(to)
    return out
