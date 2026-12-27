"""Límite de uso: el prototipo no diagnostica ni receta.

Se aplica a la pregunta (antes de llamar a la IA) y a la respuesta (antes de mostrarla). Es una barrera por reglas:
reduce el riesgo, no lo elimina. No convierte esto en un dispositivo médico.
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

RULES = json.loads((Path(__file__).resolve().parent.parent / "data" / "rules.json").read_text(encoding="utf-8"))
REFUSAL: str = RULES["negativa"]


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower())
    return re.sub(r"\s+", " ", "".join(c for c in text if unicodedata.category(c) != "Mn"))


def _hits(patterns: list[str], text: str) -> bool:
    plain = _plain(text)
    return any(re.search(p, plain) for p in patterns)


def question_blocked(text: str) -> bool:
    return _hits(RULES["preguntas_bloqueadas"], text)


def answer_blocked(text: str) -> bool:
    return _hits(RULES["respuestas_bloqueadas"], text)
