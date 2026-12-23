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
