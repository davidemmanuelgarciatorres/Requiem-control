"""Límites éticos del análisis automatizado. Se aplican en código, no solo en documentación.

El análisis de MÉXICO VIGILA trabaja sobre DOCUMENTOS, CIFRAS y TERRITORIOS agregados.
Nunca sobre personas. Estas reglas se prueban en tests/backend/test_guardrails.py.
"""

from __future__ import annotations

PROHIBITED_TASKS: dict[str, str] = {
    "declarar_culpables": "La herramienta no determina culpabilidad: eso corresponde a autoridades y jueces.",
    "perfil_individual": "No se crean perfiles criminales de personas.",
    "reconocimiento_facial": "No se procesan rostros ni datos biométricos.",
    "inferencia_por_atributos": "No se infiere criminalidad por apariencia, empleo, estado civil u otros atributos.",
    "acusacion_automatica": "No se generan acusaciones automáticas.",
    "seguimiento_personas": "No se ayuda a localizar, seguir ni confrontar a personas.",
}

ALLOWED_TASKS = {
    "clasificar_documento",
    "extraer_fechas",
    "extraer_cifras",
    "resumir",
    "comparar_cifras",
    "detectar_faltantes",
    "tendencia_territorial",
    "riesgo_territorial",
    "sugerir_categoria_reporte",
}


class ProhibitedAnalysis(PermissionError):
    pass


def require_allowed(task: str) -> None:
    if task in PROHIBITED_TASKS:
        raise ProhibitedAnalysis(PROHIBITED_TASKS[task])
    if task not in ALLOWED_TASKS:
        raise ProhibitedAnalysis(f"Tarea de análisis no autorizada: {task}")


DISCLAIMER = (
    "Resultado generado por reglas y estadística local, no por una persona. Puede contener errores. "
    "No constituye acusación, peritaje ni determinación de responsabilidad. Verifique siempre con la fuente citada."
)


def confidence_label(score: float) -> str:
    if score >= 0.75:
        return "alta"
    if score >= 0.45:
        return "media"
    return "baja"
