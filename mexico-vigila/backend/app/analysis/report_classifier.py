"""Sugerencia de categoría para reportes ciudadanos (apoyo a moderación, nunca decisión final)
y detección de datos personales que la persona quizá no quiso incluir."""

from __future__ import annotations

import re

from ..core.catalogs import REPORT_CATEGORIES
from .guardrails import confidence_label, require_allowed
from .textutils import fold

LEXICON: dict[str, list[str]] = {
    "desaparicion": ["desaparec", "no localizad", "no ha regresado", "no regreso", "no aparece", "perdimos contacto",
                     "sin saber de", "levantaron", "se lo llevaron", "se la llevaron"],
    "amenaza": ["amenaz", "intimid", "me dijeron que me iban", "advertencia", "hostig"],
    "extorsion": ["extors", "cobro de piso", "derecho de piso", "cuota", "pagar para", "nos piden dinero"],
    "trata": ["trata", "explotacion", "le quitaron sus documentos", "oferta de trabajo falsa", "prostitu", "forzad"],
    "violencia_sexual": ["abuso sexual", "violacion", "acoso sexual", "tocamiento", "violencia sexual"],
    "reclutamiento": ["reclut", "ofrecen dinero a jovenes", "halcon", "invitan a trabajar con", "enganch"],
    "homicidio": ["homicid", "asesin", "mataron", "cuerpo sin vida", "disparos", "balacera"],
    "corrupcion": ["corrup", "soborno", "mordida", "moche", "desvio", "funcionario pidio dinero"],
    "riesgo_menores": ["menor", "nino", "nina", "adolescente", "escuela", "secundaria", "primaria"],
}  # fmt: skip


def suggest_category(text: str) -> dict:
    require_allowed("sugerir_categoria_reporte")
    t = fold(text)
    scores = {cat: sum(1 for kw in kws if kw in t) for cat, kws in LEXICON.items()}
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    best, best_hits = ranked[0]
    if best_hits == 0:
        return {"category": "otro", "label": REPORT_CATEGORIES["otro"], "confidence": 0.0, "confidence_label": "baja"}
    total = sum(scores.values())
    conf = round(best_hits / total * min(1.0, best_hits / 2), 2)
    return {"category": best, "label": REPORT_CATEGORIES[best], "confidence": conf,
            "confidence_label": confidence_label(conf),
            "note": "Sugerencia automática por palabras clave para el equipo de moderación."}  # fmt: skip


_PATTERNS = {
    "telefono": re.compile(r"(?<!\d)(?:\+?52[\s-]?)?(?:\d[\s-]?){10}(?!\d)"),
    "correo": re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),
    "curp": re.compile(r"\b[A-Z][AEIOUX][A-Z]{2}\d{6}[HM][A-Z]{5}[A-Z0-9]\d\b", re.I),
    "placa_o_rfc": re.compile(r"\b[A-Z&Ñ]{3,4}\d{6}[A-Z0-9]{3}\b", re.I),
}

PERSONAL_DATA_HINT = {
    "telefono": "Parece incluir un número telefónico.",
    "correo": "Parece incluir un correo electrónico.",
    "curp": "Parece incluir una CURP.",
    "placa_o_rfc": "Parece incluir un RFC.",
}


def detect_personal_data(text: str) -> list[str]:
    return [kind for kind, pattern in _PATTERNS.items() if pattern.search(text)]
