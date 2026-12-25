"""Interpretación barata de la petición, sin gastar tokens: nivel de modelo y permisos que da el propio usuario."""

import re
import unicodedata
from typing import Literal

Tier = Literal["economy", "standard", "advanced"]

COMPLEX = (
    "analiza", "compara", "disena", "arquitectura", "estrategia", "plan ", "planifica", "investiga", "demuestra",
    "depura", "refactor", "por que", "ventajas", "informe", "explica a fondo", "proyecto",
)  # fmt: skip
DEEP = ("piensa a fondo", "piensalo bien", "modo avanzado", "maximo razonamiento", "tomate tu tiempo")


def plain(text: str) -> str:
    """Minúsculas y sin acentos, para comparar."""
    norm = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in norm if unicodedata.category(c) != "Mn")


def is_complex(text: str) -> bool:
    t = plain(text)
    return len(t) > 400 or any(h in t for h in COMPLEX)


def choose_tier(text: str, mode: str, requested: Tier | None = None) -> Tier:
    if requested:
        return requested
    deep, hard = any(d in plain(text) for d in DEEP), is_complex(text)
    if mode == "economico":
        return "standard" if deep else "economy"
    if mode == "equilibrado":
        return "advanced" if deep else "standard" if hard else "economy"
    return "advanced" if deep or hard else "standard"


# Problemas y decisiones: no hacen falta más palabras, hace falta pensarlos.
PROBLEM = re.compile(
    r"\b(solucion\w*|resuelv\w*|resolver|arregl\w*|repar\w*|problema\w*|error\w*|falla\w*|no (me )?(funciona|sirve|jala|deja|"
    r"abre|carga|enciende|prende)|como (le hago|puedo|podria|hago|consigo|logro)|que (hago|harias|me recomiendas|opinas|me "
    r"conviene)|recomiend\w*|conviene|decid\w*|opcion\w*|alternativa\w*|idea\w*|mejorar|negocio\w*|ganar dinero|inviert\w*|"
    r"presupuesto|ahorrar)\b"
)
ORDER = re.compile(
    r"^(pon|ponme|reproduce|toca|pausa|quita|sigue|continua|siguiente|anterior|sube|subele|baja|bajale|cambia|salta|abre|"
    r"alarma|despiertame|temporizador|recuerdame|avisame|que hora|que dia es|que suena|que cancion|cuanto (es|son))\b"
)
# Señales de que hay más de una cosa que hacer, o de que toca elegir.
MORE = re.compile(
    r"[,;]|:(?!\d)| y | luego | despues | entonces |\b(algo|algun\w*|cualquier\w*|gust\w*|video\w*|busca\w*|entra|metete|si)\b"
)


def is_order(text: str) -> bool:
    """Una orden corta de una sola acción. Ante la duda, no: que lo piense el modelo bueno."""
    t = re.sub(r"^(oye |hey )?booths[ ,]*|[¿?¡!.]|\bpor favor\b", "", plain(text)).strip()
    return len(t) <= 80 and bool(ORDER.match(t)) and not MORE.search(t)


def choose_effort(text: str, *, voice: bool = False) -> str:
    """Cuánto razonar. Pensar de más hace esperar, y pensar de menos es lo que da respuestas flojas."""
    t = plain(text)
    if any(d in t for d in DEEP):
        return "xhigh"
    if is_order(text) or (len(t) <= 25 and "?" not in t and not PROBLEM.search(t)):
        return "low"
    if is_complex(text) or PROBLEM.search(t):
        return "medium" if voice else "high"
    return "low" if voice else "medium"


def asks_to_remember(text: str) -> bool:
    """¿El usuario pide expresamente guardar algo? Lo decide el código, no el modelo."""
    t = plain(text)
    return bool(
        re.search(r"\b(recuerda|acuerdate|memoriza|no olvides|ten en cuenta|remember)\b", t)
        or re.search(r"\b(guarda|guardalo|apunta|anota|conserva)\w*\b.*\b(memoria|recuerdo|preferencia)", t)
    )


YES = re.compile(
    r"^(si|sip|dale|adelante|hazlo|ok|okey|vale|confirmo|apruebo|aprobado|procede|yes)( por favor)?[.! ]*$"
)
NO = re.compile(r"^(no|nop|cancela|cancelalo|mejor no|dejalo|detente|para|stop)( gracias)?[.! ]*$")


def yes_no(text: str) -> bool | None:
    t = plain(text).strip()
    return True if YES.match(t) else False if NO.match(t) else None
