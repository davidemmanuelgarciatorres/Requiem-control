"""Catálogos cerrados. Toda entrada del usuario se valida contra ellos."""

from __future__ import annotations

# Claves de entidad federativa del Marco Geoestadístico del INEGI (CVE_ENT) e ISO 3166-2:MX.
STATES: dict[str, dict[str, str]] = {
    "01": {"name": "Aguascalientes", "iso": "MX-AGU"},
    "02": {"name": "Baja California", "iso": "MX-BCN"},
    "03": {"name": "Baja California Sur", "iso": "MX-BCS"},
    "04": {"name": "Campeche", "iso": "MX-CAM"},
    "05": {"name": "Coahuila de Zaragoza", "iso": "MX-COA"},
    "06": {"name": "Colima", "iso": "MX-COL"},
    "07": {"name": "Chiapas", "iso": "MX-CHP"},
    "08": {"name": "Chihuahua", "iso": "MX-CHH"},
    "09": {"name": "Ciudad de México", "iso": "MX-CMX"},
    "10": {"name": "Durango", "iso": "MX-DUR"},
    "11": {"name": "Guanajuato", "iso": "MX-GUA"},
    "12": {"name": "Guerrero", "iso": "MX-GRO"},
    "13": {"name": "Hidalgo", "iso": "MX-HID"},
    "14": {"name": "Jalisco", "iso": "MX-JAL"},
    "15": {"name": "México", "iso": "MX-MEX"},
    "16": {"name": "Michoacán de Ocampo", "iso": "MX-MIC"},
    "17": {"name": "Morelos", "iso": "MX-MOR"},
    "18": {"name": "Nayarit", "iso": "MX-NAY"},
    "19": {"name": "Nuevo León", "iso": "MX-NLE"},
    "20": {"name": "Oaxaca", "iso": "MX-OAX"},
    "21": {"name": "Puebla", "iso": "MX-PUE"},
    "22": {"name": "Querétaro", "iso": "MX-QUE"},
    "23": {"name": "Quintana Roo", "iso": "MX-ROO"},
    "24": {"name": "San Luis Potosí", "iso": "MX-SLP"},
    "25": {"name": "Sinaloa", "iso": "MX-SIN"},
    "26": {"name": "Sonora", "iso": "MX-SON"},
    "27": {"name": "Tabasco", "iso": "MX-TAB"},
    "28": {"name": "Tamaulipas", "iso": "MX-TAM"},
    "29": {"name": "Tlaxcala", "iso": "MX-TLA"},
    "30": {"name": "Veracruz de Ignacio de la Llave", "iso": "MX-VER"},
    "31": {"name": "Yucatán", "iso": "MX-YUC"},
    "32": {"name": "Zacatecas", "iso": "MX-ZAC"},
}

REPORT_CATEGORIES: dict[str, str] = {
    "desaparicion": "Desapariciones",
    "amenaza": "Amenazas",
    "extorsion": "Extorsiones",
    "trata": "Trata de personas",
    "violencia_sexual": "Violencia sexual",
    "reclutamiento": "Reclutamiento forzado",
    "homicidio": "Homicidios",
    "corrupcion": "Posible corrupción",
    "riesgo_menores": "Riesgos para menores",
    "otro": "Otros incidentes",
}

URGENCY: dict[str, str] = {
    "baja": "Baja — sin peligro inmediato",
    "media": "Media — preocupación que requiere atención",
    "alta": "Alta — riesgo probable en los próximos días",
    "critica": "Crítica — peligro inmediato (llame al 911)",
}

# Ciclo de vida de un registro. Ninguno equivale a una acusación ni a una denuncia formal.
REPORT_STATUS: dict[str, str] = {
    "informacion_inicial": "Información inicial",
    "pendiente_verificacion": "Pendiente de verificación",
    "corroborada": "Información corroborada",
    "canalizada": "Canalizado a una autoridad",
    "cerrada": "Cerrado",
}

STATUS_TRANSITIONS: dict[str, set[str]] = {
    "informacion_inicial": {"pendiente_verificacion", "canalizada", "cerrada"},
    "pendiente_verificacion": {"corroborada", "canalizada", "cerrada"},
    "corroborada": {"canalizada", "cerrada"},
    "canalizada": {"cerrada"},
    "cerrada": set(),
}

SOURCE_TYPES: dict[str, str] = {
    "oficial": "Información oficial (documento o base de datos de una institución)",
    "declaracion": "Declaración pública (dicho de una persona servidora pública)",
    "ciudadano": "Reporte ciudadano (no verificado)",
    "academico": "Investigación académica",
    "periodistico": "Periodismo",
}

VENUE_TYPES: dict[str, str] = {
    "conferencia_matutina": "Conferencia matutina",
    "discurso": "Discurso",
    "entrevista": "Entrevista",
    "comunicado": "Comunicado",
    "informe": "Informe gubernamental",
    "comparecencia": "Comparecencia",
    "publicacion": "Publicación institucional",
}

CLAIM_KINDS: dict[str, str] = {
    "factual": "Afirmación factual (verificable con datos)",
    "opinion": "Opinión o valoración (no se califica)",
    "promesa": "Promesa o compromiso a futuro (no se califica como verdadero/falso)",
}

RATINGS: dict[str, str] = {
    "verificado": "Verificado",
    "mayormente_verificado": "Mayormente verificado",
    "enganoso": "Engañoso",
    "falso": "Falso",
    "fuera_de_contexto": "Fuera de contexto",
    "evidencia_insuficiente": "Evidencia insuficiente",
}

RATING_DEFINITIONS: dict[str, str] = {
    "verificado": "La afirmación coincide con las fuentes oficiales del periodo citado.",
    "mayormente_verificado": "Coincide en lo esencial; hay imprecisiones menores que no cambian la conclusión.",
    "enganoso": "Contiene datos reales presentados de forma que llevan a una conclusión equivocada.",
    "falso": "Las fuentes oficiales disponibles contradicen la afirmación.",
    "fuera_de_contexto": "El dato es real pero corresponde a otro periodo, lugar o universo de medición.",
    "evidencia_insuficiente": "No existen fuentes públicas suficientes para confirmar ni desmentir.",
}

TRANSPARENCY_CATEGORIES: dict[str, str] = {
    "presupuesto": "Presupuestos",
    "contrato": "Contratos",
    "auditoria": "Auditorías",
    "informe": "Informes oficiales",
    "estadistica": "Estadísticas",
    "resultado": "Resultados institucionales",
    "declaracion": "Declaraciones gubernamentales",
}

ALERT_KINDS: dict[str, str] = {
    "seguridad": "Seguridad pública",
    "proteccion_civil": "Protección civil",
    "busqueda": "Búsqueda de personas (fichas oficiales)",
    "salud": "Salud",
}

DOCUMENT_TYPES: dict[str, str] = {
    "informe_estadistico": "Informe estadístico",
    "comunicado": "Comunicado",
    "version_estenografica": "Versión estenográfica",
    "contrato": "Contrato",
    "auditoria": "Informe de auditoría",
    "presupuesto": "Presupuesto",
    "normativa": "Normativa (DOF)",
    "otro": "Otro",
}

DOCUMENT_PUBLISHERS: list[str] = [
    "INEGI",
    "SESNSP",
    "FGR",
    "Diario Oficial de la Federación",
    "Auditoría Superior de la Federación",
    "Comisión Nacional de Búsqueda",
    "Gobierno estatal",
    "Plataforma Nacional de Transparencia",
    "Otra institución",
]
