"""Inteligencia documental local: extracción, fechas, cifras, resúmenes, comparación y faltantes.

Todo se ejecuta en el servidor propio, sin servicios externos ni modelos de pago. Cada resultado
incluye la página de origen para que una persona pueda comprobarlo en el documento.
"""

from __future__ import annotations

import io
import math
import re
from collections import Counter
from dataclasses import asdict, dataclass

from pypdf import PdfReader

from .guardrails import DISCLAIMER, confidence_label, require_allowed
from .textutils import STOPWORDS, content_words, fold, sentences

MONTHS = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7,
    "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12,
}  # fmt: skip
_M = "(" + "|".join(MONTHS) + ")"
ORDINALS = {"primer": 1, "primero": 1, "segundo": 2, "tercer": 3, "tercero": 3, "cuarto": 4}

# --- extracción --------------------------------------------------------------------------------


class UnsupportedDocument(ValueError):
    pass


def extract_pages(data: bytes, filename: str) -> list[str]:
    """Devuelve el texto por página. PDF con capa de texto, TXT o Markdown.

    Limitación documentada: los PDF escaneados (solo imagen) no tienen texto; se requiere OCR
    (p. ej. Tesseract, gratuito) que no se incluye por defecto."""
    name = filename.lower()
    if data[:5] == b"%PDF-" or name.endswith(".pdf"):
        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise UnsupportedDocument("El PDF está protegido con contraseña.")
            pages = [(page.extract_text() or "").strip() for page in reader.pages]
        except UnsupportedDocument:
            raise
        except Exception as exc:  # PDF dañado
            raise UnsupportedDocument("No se pudo leer el PDF.") from exc
        if not any(pages):
            raise UnsupportedDocument("El PDF no contiene texto extraíble (¿es un escaneo? requiere OCR).")
        return pages
    if name.endswith((".txt", ".md", ".csv")):
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = data.decode("latin-1")
        # Un salto de página (\f) separa páginas en textos exportados.
        return [p.strip() for p in text.split("\f")]
    raise UnsupportedDocument("Formato no admitido. Use PDF con texto, TXT o MD.")


# --- fechas ------------------------------------------------------------------------------------

_DATE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("fecha", re.compile(rf"\b(\d{{1,2}})\s+de\s+{_M}\s+(?:de|del)\s+(\d{{4}})\b", re.I)),
    ("fecha", re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")),
    ("fecha", re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")),
    ("trimestre", re.compile(r"\b(primer|segundo|tercer|cuarto)\s+trimestre\s+(?:de|del)\s+(\d{4})\b", re.I)),
    ("semestre", re.compile(r"\b(primer|segundo)\s+semestre\s+(?:de|del)\s+(\d{4})\b", re.I)),
    ("mes", re.compile(rf"\b{_M}\s+(?:de|del)\s+(\d{{4}})\b", re.I)),
    ("anio", re.compile(r"\b(?:en|de|del|año|ejercicio|periodo)\s+((?:19|20)\d{2})\b", re.I)),
]


@dataclass
class DateMention:
    text: str
    kind: str
    normalized: str
    page: int
    context: str


def _normalize_date(kind: str, m: re.Match[str]) -> str | None:
    g = m.groups()
    try:
        if kind == "fecha" and len(g) == 3 and g[1].isalpha():
            d, mo, y = int(g[0]), MONTHS[g[1].lower()], int(g[2])
        elif kind == "fecha" and m.re.pattern.startswith(r"\b(\d{4})"):
            y, mo, d = int(g[0]), int(g[1]), int(g[2])
        elif kind == "fecha":
            d, mo, y = int(g[0]), int(g[1]), int(g[2])
        elif kind == "trimestre":
            return f"{g[1]}-T{ORDINALS[g[0].lower()]}"
        elif kind == "semestre":
            return f"{g[1]}-S{ORDINALS[g[0].lower()]}"
        elif kind == "mes":
            return f"{int(g[1]):04d}-{MONTHS[g[0].lower()]:02d}"
        else:
            return g[0]
    except (KeyError, ValueError):
        return None
    if not (1 <= mo <= 12 and 1 <= d <= 31 and 1900 <= y <= 2100):
        return None
    return f"{y:04d}-{mo:02d}-{d:02d}"


def _context(text: str, start: int, end: int, radius: int = 90) -> str:
    a, b = max(0, start - radius), min(len(text), end + radius)
    snippet = re.sub(r"\s+", " ", text[a:b]).strip()
    return ("…" if a > 0 else "") + snippet + ("…" if b < len(text) else "")


def _mask(text: str, spans: list[tuple[int, int]]) -> str:
    chars = list(text)
    for a, b in spans:
        for i in range(a, b):
            chars[i] = " "
    return "".join(chars)


def find_dates(pages: list[str]) -> list[DateMention]:
    require_allowed("extraer_fechas")
    found: list[DateMention] = []
    for page_no, text in enumerate(pages, start=1):
        work = text
        for kind, pattern in _DATE_PATTERNS:
            spans = []
            for m in pattern.finditer(work):
                norm = _normalize_date(kind, m)
                if norm:
                    found.append(DateMention(m.group(0), kind, norm, page_no, _context(text, *m.span())))
                spans.append(m.span())
            work = _mask(work, spans)  # evita contar "marzo de 2024" dentro de "3 de marzo de 2024"
    return found


def date_spans(text: str) -> list[tuple[int, int]]:
    spans = []
    for _, pattern in _DATE_PATTERNS[:6]:
        spans += [m.span() for m in pattern.finditer(text)]
    return spans


# --- cifras ------------------------------------------------------------------------------------

_NUMBER = re.compile(
    r"(?P<cur>\$\s?)?(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?P<unit>\s?%|\s+por\s+ciento|\s+mil\s+millones|\s+millones|\s+mdp|\s+mil\b)?",
    re.I,
)

INDICATORS: dict[str, str] = {
    "homicid": "homicidios",
    "feminicid": "feminicidios",
    "desaparec": "desapariciones",
    "no localizad": "desapariciones",
    "extorsi": "extorsiones",
    "secuestr": "secuestros",
    "robo": "robos",
    "trata": "trata de personas",
    "presupuest": "presupuesto",
    "contrat": "contratos",
    "victima": "víctimas",
    "denuncia": "denuncias",
    "carpetas de investigacion": "carpetas de investigación",
    "detenid": "detenciones",
    "observacion": "observaciones de auditoría",
    "auditori": "auditorías",
    "fosa": "fosas",
    "busqueda": "búsquedas",
}


@dataclass
class Figure:
    text: str
    value: float
    unit: str
    indicator: str | None
    period: str | None
    page: int
    context: str


GENERIC_INDICATORS = {"víctimas", "denuncias", "carpetas de investigación"}


def _indicator(before: str, after: str) -> str | None:
    """Indicador más cercano a la cifra. Los sustantivos genéricos (víctimas, denuncias) solo se usan
    si no hay un delito o concepto específico cerca: «2,400 víctimas de homicidio» → homicidios."""
    fb, fa = fold(before), fold(after)
    best: dict[bool, tuple[int, str]] = {}
    for stem, name in INDICATORS.items():
        dists = []
        pos = fb.rfind(stem)
        if pos >= 0:
            dists.append(len(fb) - pos)
        pos = fa.find(stem)
        if pos >= 0:
            dists.append(pos)
        if not dists:
            continue
        generic = name in GENERIC_INDICATORS
        d = min(dists)
        if generic not in best or d < best[generic][0]:
            best[generic] = (d, name)
    if False in best:
        return best[False][1]
    return best[True][1] if True in best else None


def _sentence_period(sentence: str) -> str | None:
    pages = find_dates([sentence])
    for kind in ("trimestre", "semestre", "mes", "fecha", "anio"):
        for d in pages:
            if d.kind == kind:
                return d.normalized[:4] if kind in ("fecha", "anio") else d.normalized
    return None


def find_figures(pages: list[str]) -> list[Figure]:
    require_allowed("extraer_cifras")
    out: list[Figure] = []
    for page_no, text in enumerate(pages, start=1):
        for sentence in sentences(text):
            masked = _mask(sentence, date_spans(sentence))
            period = _sentence_period(sentence)
            for m in _NUMBER.finditer(masked):
                raw = m.group("num")
                unit_raw = (m.group("unit") or "").strip().lower()
                if not m.group("cur") and not unit_raw and "," not in raw and "." not in raw:
                    n = int(raw)
                    if 1900 <= n <= 2100 or n < 10:  # años y numerales sueltos
                        continue
                    nxt = masked[m.end() : m.end() + 2]
                    if nxt.startswith(".") or nxt.startswith(")"):  # numeración de listas
                        continue
                value = float(raw.replace(",", ""))
                unit = "cantidad"
                if unit_raw in {"%", "por ciento"}:
                    unit = "porcentaje"
                elif unit_raw == "mil millones":
                    value *= 1e9
                elif unit_raw in {"millones", "mdp"}:
                    value *= 1e6
                elif unit_raw == "mil":
                    value *= 1e3
                if m.group("cur") or "pesos" in fold(sentence[m.end() : m.end() + 25]) or unit_raw == "mdp":
                    unit = "pesos"
                indicator = _indicator(masked[max(0, m.start() - 80) : m.start()], masked[m.end() : m.end() + 40])
                out.append(Figure(m.group(0).strip(), value, unit, indicator, period, page_no, sentence[:300]))
    return out


# --- resumen extractivo ------------------------------------------------------------------------


def summarize(pages: list[str], max_sentences: int = 5) -> list[dict]:
    """Selecciona las oraciones más representativas (frecuencia de términos), en su orden original,
    cada una con su página. No reescribe ni inventa: cita textualmente."""
    require_allowed("resumir")
    items: list[tuple[int, int, str]] = []
    freq: Counter[str] = Counter()
    for page_no, text in enumerate(pages, start=1):
        for idx, s in enumerate(sentences(text)):
            items.append((page_no, idx, s))
            freq.update(content_words(s))
    if not items:
        return []
    top = freq.most_common(1)[0][1]
    scored = []
    for order, (page_no, _, s) in enumerate(items):
        ws = content_words(s)
        if len(ws) < 4:
            continue
        score = sum(freq[w] / top for w in ws) / math.sqrt(len(ws))
        if re.search(r"\d", s):
            score *= 1.25  # las oraciones con datos suelen ser las informativas
        scored.append((score, order, page_no, s))
    best = sorted(scored, reverse=True)[:max_sentences]
    return [{"page": p, "text": s} for _, _, p, s in sorted(best, key=lambda x: x[1])]


# --- clasificación de documentos ---------------------------------------------------------------

DOC_TYPE_KEYWORDS: dict[str, list[str]] = {
    "informe_estadistico": ["incidencia", "tasa", "estadistic", "por cada 100 mil", "serie", "metodolog",
                            "carpetas de investigacion", "victimas", "cifras"],
    "comunicado": ["comunicado", "boletin", "informa", "anuncio", "a la opinion publica"],
    "version_estenografica": ["version estenografica", "pregunta", "interlocutor", "presidenta", "presidente",
                              "conferencia", "buenos dias"],
    "contrato": ["contrato", "proveedor", "contratista", "clausula", "vigencia", "adjudicacion", "licitacion"],
    "auditoria": ["auditoria", "observaciones", "fiscalizacion", "cuenta publica", "solventar", "recomendaciones"],
    "presupuesto": ["presupuesto", "egresos", "ejercido", "aprobado", "modificado", "ramo", "capitulo"],
    "normativa": ["decreto", "acuerdo", "diario oficial", "articulo", "transitorio", "se expide", "lineamientos"],
}  # fmt: skip


def classify_document(pages: list[str]) -> dict:
    require_allowed("clasificar_documento")
    text = fold(" ".join(pages))
    scores: dict[str, float] = {}
    evidence: dict[str, list[str]] = {}
    for doc_type, kws in DOC_TYPE_KEYWORDS.items():
        hits = [kw for kw in kws if kw in text]
        counts = sum(min(text.count(kw), 5) for kw in hits)
        scores[doc_type] = len(hits) + 0.2 * counts
        evidence[doc_type] = hits
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    best, best_score = ranked[0]
    total = sum(scores.values())
    if best_score == 0:
        return {"type": "otro", "confidence": 0.0, "confidence_label": "baja", "matched": [],
                "alternatives": [], "note": "No se encontraron términos característicos."}  # fmt: skip
    second = ranked[1][1]
    conf = round(min(1.0, (best_score / total) * 0.6 + (best_score - second) / (best_score + 1) * 0.4), 2)
    return {
        "type": best,
        "confidence": conf,
        "confidence_label": confidence_label(conf),
        "matched": evidence[best],
        "alternatives": [{"type": t, "score": round(s, 2)} for t, s in ranked[1:3] if s > 0],
        "note": "Clasificación por palabras clave; revise el documento antes de usarla.",
    }


# --- información faltante ----------------------------------------------------------------------

PUBLISHER_HINTS = ["inegi", "secretariado ejecutivo", "sesnsp", "fiscalia", "auditoria superior", "comision nacional",
                   "gobierno del estado", "secretaria", "instituto", "diario oficial", "plataforma nacional"]  # fmt: skip


def missing_information(pages: list[str], doc_type: str | None = None) -> list[dict]:
    require_allowed("detectar_faltantes")
    text = fold(" ".join(pages))
    dates = find_dates(pages)
    figures = find_figures(pages)
    checks = [
        ("fecha_publicacion", "Fecha de emisión o publicación", any(d.kind == "fecha" for d in dates)),
        ("periodo_referencia", "Periodo de referencia de los datos",
         any(d.kind in {"mes", "trimestre", "semestre", "anio"} for d in dates)),
        ("institucion_emisora", "Institución que emite el documento", any(h in text for h in PUBLISHER_HINTS)),
        ("fuente_metodologia", "Fuente o nota metodológica", any(k in text for k in ("fuente", "metodolog"))),
        ("unidad_medida", "Unidad de medida de las cifras",
         any(f.unit != "cantidad" for f in figures) or "por cada 100 mil" in text or "tasa" in text),
    ]  # fmt: skip
    if doc_type == "contrato":
        checks += [
            ("monto", "Monto del contrato", any(f.unit == "pesos" for f in figures)),
            ("proveedor", "Proveedor o contratista", "proveedor" in text or "contratista" in text),
            ("vigencia", "Vigencia del contrato", "vigencia" in text),
        ]
    if doc_type == "auditoria":
        checks += [
            ("observaciones", "Número de observaciones", "observacion" in text),
            ("entidad_fiscalizada", "Entidad fiscalizada", "fiscalizad" in text or "auditad" in text),
        ]
    return [{"field": k, "label": label, "present": ok} for k, label, ok in checks]


# --- comparación entre documentos --------------------------------------------------------------


def compare_figures(a: list[Figure], b: list[Figure], tolerance: float = 0.01) -> dict:
    """Empareja cifras de dos documentos por indicador, unidad y periodo. Una diferencia NO prueba
    un error ni una mentira: puede deberse a fechas de corte, definiciones o actualizaciones."""
    require_allowed("comparar_cifras")
    matches, differences = [], []
    for fa in a:
        if not fa.indicator:
            continue
        for fb in b:
            if fb.indicator != fa.indicator or fb.unit != fa.unit:
                continue
            if fa.period and fb.period and fa.period != fb.period:
                continue
            same_period = bool(fa.period and fb.period)
            base = max(abs(fa.value), abs(fb.value), 1e-9)
            delta = (fb.value - fa.value) / base
            pair = {"indicator": fa.indicator, "unit": fa.unit, "period": fa.period or fb.period,
                    "same_period_confirmed": same_period, "a": asdict(fa), "b": asdict(fb),
                    "relative_difference": round(delta, 4)}  # fmt: skip
            (matches if abs(delta) <= tolerance else differences).append(pair)
    for d in differences:
        d["confidence_label"] = "media" if d["same_period_confirmed"] else "baja"
    return {
        "consistent": matches[:50],
        "possible_inconsistencies": sorted(differences, key=lambda d: -abs(d["relative_difference"]))[:50],
        "note": "Posible inconsistencia ≠ falsedad. Revise fechas de corte, definiciones y universo de "
        "cada fuente antes de concluir. " + DISCLAIMER,
    }


# --- búsqueda de evidencia para una afirmación -------------------------------------------------


def claim_terms(claim: str) -> list[str]:
    return [w for w in content_words(claim) if w not in STOPWORDS][:12]


def figures_in_claim(claim: str) -> list[Figure]:
    return find_figures([claim])
