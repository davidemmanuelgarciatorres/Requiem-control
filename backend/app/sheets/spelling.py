"""Revisar → Ortografía: palabras de los textos de una hoja que no están en el diccionario, y sugerencias.

Diccionarios libres de LibreOffice (español de México) y SCOWL (inglés), en el servidor: no se envía nada fuera. Solo
lee; los cambios los hace la persona, palabra por palabra, como cualquier edición (con deshacer). Como Excel, no revisa
fórmulas, palabras en mayúsculas, con números, ni direcciones de internet o correo.
"""

import re
import unicodedata
import uuid
from functools import lru_cache
from itertools import islice
from pathlib import Path
from typing import Any, Literal

from spylls.hunspell import Dictionary  # type: ignore[import-untyped]
from sqlalchemy import text
from sqlalchemy.orm import Session

Language = Literal["es", "en"]
FOLDER = Path(__file__).parent / "dictionaries"
MAX_CELLS = 50_000
MAX_ISSUES = 500
MAX_WORD = 40  # más larga no es una palabra (y buscar parecidas tardaría)
MAX_SUGGESTIONS = 6

_SKIP = re.compile(r"\S*(?:://|www\.|@)\S*|\S*\w\.\w{2,}\S*|\S*[\d_#\\/]\S*", re.IGNORECASE)
_WORD = re.compile(r"[^\W\d_]+(?:['’-][^\W\d_]+)*")


@lru_cache(maxsize=2)
def _dictionary(language: Language) -> Any:
    return Dictionary.from_files(str(FOLDER / language / "index"))


@lru_cache(maxsize=20_000)
def known(word: str, language: Language) -> bool:
    d = _dictionary(language)
    plain = word.replace("’", "'")
    return bool(d.lookup(plain)) or ("-" in plain and all(d.lookup(x) for x in plain.split("-")))


def words(raw: str) -> list[tuple[int, str]]:
    """Las palabras que se revisan de un texto y dónde empieza cada una."""
    blank = _SKIP.sub(lambda m: " " * len(m.group()), raw)
    return [
        (m.start(), m.group())
        for m in _WORD.finditer(blank)
        if 1 < len(m.group()) <= MAX_WORD and not m.group().isupper()
    ]


def check(db: Session, sheet_id: uuid.UUID, language: Language, ignore: set[str]) -> dict[str, Any]:
    """Las palabras desconocidas de la hoja, en orden de lectura (`ignore`: el diccionario personal, en minúsculas)."""
    rows = db.execute(
        text(
            "SELECT row, col, input FROM sheet_cells WHERE sheet_id = :s AND value->>'t' = 's' AND input IS NOT NULL "
            "AND input NOT LIKE '=%' ORDER BY row, col LIMIT :n"
        ),
        {"s": sheet_id, "n": MAX_CELLS + 1},
    ).all()
    out: list[dict[str, Any]] = []
    for r, c, raw in rows[:MAX_CELLS]:
        for start, word in words(raw):
            if word.casefold() in ignore or known(word, language):
                continue
            if len(out) == MAX_ISSUES:
                return {"issues": out, "truncated": True}
            out.append({"r": r, "c": c, "input": raw, "word": word, "start": start})
    return {"issues": out, "truncated": len(rows) > MAX_CELLS}


def _plain(word: str) -> str:
    return "".join(x for x in unicodedata.normalize("NFD", word.casefold()) if not unicodedata.combining(x))


@lru_cache(maxsize=2_000)
def suggest(word: str, language: Language) -> tuple[str, ...]:
    """Palabras parecidas; primero las que solo cambian en los acentos (telefono → teléfono)."""
    found = [str(x) for x in islice(_dictionary(language).suggest(word), 12)]
    return tuple(sorted(dict.fromkeys(found), key=lambda x: _plain(x) != _plain(word))[:MAX_SUGGESTIONS])
