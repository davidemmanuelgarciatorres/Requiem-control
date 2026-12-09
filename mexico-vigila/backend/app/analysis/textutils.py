"""Utilidades de texto en español sin dependencias externas."""

from __future__ import annotations

import re
import unicodedata

STOPWORDS = set(
    """a al algo algunas algunos ante antes como con contra cual cuando de del desde donde durante e el ella
    ellas ellos en entre era eran es esa esas ese eso esos esta estaba estado estan estas este esto estos fue
    fueron ha habia han hasta hay la las le les lo los mas me mi muy nada ni no nos o otra otras otro otros para
    pero poco por porque que quien se sea segun ser si sin sobre son su sus tambien tanto te tiene tienen todo
    todos tras tu un una unas uno unos y ya fue sera seran cada mismo misma asi aun bien dicho dicha mediante
    sido siendo entonces solo puede pueden debe deben dijo ademas""".split()
)

_WORD = re.compile(r"[a-záéíóúüñ]+", re.IGNORECASE)
_SENTENCE = re.compile(r"(?<=[.!?;])\s+(?=[A-ZÁÉÍÓÚÑ¿¡0-9])")


def fold(text: str) -> str:
    """Minúsculas sin acentos, para comparar."""
    norm = unicodedata.normalize("NFD", text.lower())
    return "".join(ch for ch in norm if unicodedata.category(ch) != "Mn")


def words(text: str) -> list[str]:
    return [fold(w) for w in _WORD.findall(text)]


def content_words(text: str) -> list[str]:
    return [w for w in words(text) if w not in STOPWORDS and len(w) > 2]


def sentences(text: str) -> list[str]:
    flat = re.sub(r"\s+", " ", text).strip()
    if not flat:
        return []
    return [s.strip() for s in _SENTENCE.split(flat) if len(s.strip()) > 1]
