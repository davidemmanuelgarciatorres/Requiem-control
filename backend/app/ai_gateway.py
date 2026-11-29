"""Puerta única hacia los proveedores de IA: enrutamiento por complejidad y control de costos.

Los agentes y el asistente NO eligen modelo ni proveedor: piden una tarea («simple» o «compleja») y esta
capa decide, siempre dentro de lo que permite el plan de la organización:

1. Ruta: el plan define en `plans.features` su modelo para tareas simples (`ai_model_simple`) y para
   complejas (`ai_model_complex`). Nunca se usa un modelo fuera de esos dos (techo del plan).
2. Protecciones ANTES de gastar (si alguna falla, se responde con el motor determinista, sin llamar):
   - proveedor sin credencial en el servidor o IA desactivada (`AI_PROVIDER=mock`);
   - proveedor en pausa porque agotó su cuota (429) → no se insiste ni se cambia a otro de pago;
   - límite de llamadas por minuto de la organización (abuso / repeticiones rápidas);
   - presupuesto mensual de la organización (`ai_monthly_budget_usd`) y del servidor completo;
   - caché: la misma solicitud reciente devuelve la respuesta guardada (costo 0).
3. Registro: cada intento queda en `ai_usage_events` (tokens, costo, agente, resultado), con RLS.
"""

import hashlib
import json
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app import entitlements
from app.agents.providers import (
    MODEL_CATALOG,
    AIProvider,
    ProviderError,
    ProviderResult,
    max_output_tokens,
    provider_configured,
    provider_for_model,
)
from app.config import get_settings
from app.models import AiUsageEvent
from app.security.rate_limit import RateLimiter

log = logging.getLogger("requiem.ai")

Complexity = Literal["simple", "complex"]
# Palabras que suelen pedir razonamiento (comparar, explicar causas, proyectar).
COMPLEX_HINTS = {
    "por qué", "porque", "compara", "comparar", "comparación", "tendencia", "proyecta", "proyección", "pronóstico",
    "explica", "analiza", "estrategia", "recomienda", "plan de", "why", "compare", "trend", "forecast", "explain",
    "analyze", "strategy", "recommend",
}  # fmt: skip
SKIPS = ("ai_disabled", "not_configured", "unknown_model", "cooldown", "throttled", "budget", "global_budget")


def classify_question(question: str, intents: list[str] | tuple[str, ...] = (), history_turns: int = 0) -> Complexity:
    q = question.lower()
    if len(q) > 160 or len(set(intents)) >= 2 or history_turns >= 2 or any(h in q for h in COMPLEX_HINTS):
        return "complex"
    return "simple"


def classify_facts(facts: dict[str, Any]) -> Complexity:
    """Resúmenes: pocos hallazgos → simple; mucho contexto → complejo."""
    size = len(json.dumps(facts, ensure_ascii=False, default=str))
    return "complex" if size > 2500 or len(facts.get("highlights") or []) > 4 else "simple"


@dataclass(frozen=True)
class Route:
    model: str | None
    provider: str
    complexity: Complexity
    reason: str | None = None  # por qué no hay modelo (se usa el motor determinista)


def plan_models(ent: entitlements.Entitlements) -> tuple[str, str]:
    s = get_settings()
    simple = str(ent.features.get("ai_model_simple") or s.gemini_model_basic)
    complex_ = str(ent.features.get("ai_model_complex") or simple)
    return simple, complex_


def route(ent: entitlements.Entitlements, complexity: Complexity) -> Route:
    if get_settings().ai_provider == "mock":
        return Route(None, "mock", complexity, "ai_disabled")
    simple, complex_ = plan_models(ent)
    candidates = [complex_, simple] if complexity == "complex" else [simple]
    reason = "unknown_model"
    for model in candidates:
        spec = MODEL_CATALOG.get(model)
        if spec is None:
            log.warning("Modelo desconocido en el plan %s: %s", ent.plan_code, model)
            continue
        if not provider_configured(spec.provider):
            reason = "not_configured"
            continue
        return Route(model, spec.provider, complexity)
    return Route(None, "mock", complexity, reason)


def _month_start() -> datetime:
    n = datetime.now(UTC)
    return n.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def org_spend_this_month(db: Session, org_id: uuid.UUID) -> float:
    return float(
        db.execute(
            select(func.coalesce(func.sum(AiUsageEvent.cost_usd), 0)).where(
                AiUsageEvent.organization_id == org_id, AiUsageEvent.created_at >= _month_start()
            )
        ).scalar_one()
    )


def global_spend_this_month(db: Session) -> float:
    return float(db.execute(text("SELECT ai_global_spend_since(:t)"), {"t": _month_start()}).scalar_one())


def cooldown_until(db: Session, provider: str) -> datetime | None:
    until: datetime | None = db.execute(
        text("SELECT until FROM ai_provider_cooldowns WHERE provider = :p AND until > now()"), {"p": provider}
    ).scalar_one_or_none()
    return until


def set_cooldown(db: Session, provider: str, reason: str) -> None:
    db.execute(
        text(
            "INSERT INTO ai_provider_cooldowns (provider, until, reason) VALUES (:p, :u, :r) "
            "ON CONFLICT (provider) DO UPDATE SET until = EXCLUDED.until, reason = EXCLUDED.reason"
        ),
        {"p": provider, "u": datetime.now(UTC) + timedelta(seconds=get_settings().ai_cooldown_seconds), "r": reason},
    )


def _estimate_cost(model: str, input_chars: int, max_output_tokens: int) -> float:
    spec = MODEL_CATALOG[model]
    tin = input_chars / 4  # aproximación conservadora: ~4 caracteres por token
    return (tin * spec.input_usd_per_mtok + max_output_tokens * spec.output_usd_per_mtok) / 1_000_000


class AIGateway:
    def __init__(
        self,
        db: Session,
        org_id: uuid.UUID,
        *,
        feature: str,
        user_id: uuid.UUID | None = None,
        agent_id: str | None = None,
    ) -> None:
        self.db = db
        self.org_id = org_id
        self.feature = feature
        self.user_id = user_id
        self.agent_id = agent_id
        self.ent = entitlements.for_organization(db, org_id)
        self.tier = self.ent.ai_tier
        self.last_route: Route | None = None
        self.skip_reason: str | None = None
        self.cached = False

    def _record(
        self,
        r: Route,
        status: str,
        result: ProviderResult | None = None,
        error: str | None = None,
    ) -> None:
        self.db.add(
            AiUsageEvent(
                organization_id=self.org_id,
                user_id=self.user_id,
                feature=self.feature,
                agent_id=self.agent_id,
                provider=r.provider,
                model=r.model or "none",
                complexity=r.complexity,
                status=status,
                error_code=error,
                input_tokens=result.input_tokens if result else 0,
                output_tokens=result.output_tokens if result else 0,
                cost_usd=round(result.cost_usd, 6) if result else 0,
            )
        )
        self.db.flush()

    def _cache_key(self, model: str, payload: Any) -> bytes:
        raw = json.dumps([self.feature, self.agent_id, model, self.tier, payload], ensure_ascii=False, default=str)
        return hashlib.sha256(raw.encode()).digest()

    def run(
        self,
        complexity: Complexity,
        call: Callable[[AIProvider], ProviderResult],
        *,
        cache_payload: Any,
        input_chars: int,
    ) -> ProviderResult | None:
        """Devuelve el resultado del proveedor, o None si se debe usar el motor determinista
        (`skip_reason` dice por qué). Los errores del proveedor se registran y se vuelven a lanzar."""
        s = get_settings()
        r = route(self.ent, complexity)
        self.last_route = r
        if r.model is None:
            self.skip_reason = r.reason
            return None
        assert r.model is not None

        def skip(reason: str) -> None:
            self.skip_reason = reason
            self._record(r, f"skipped_{reason}")
            log.info("IA omitida (%s) para org %s, función %s", reason, self.org_id, self.feature)

        if cooldown_until(self.db, r.provider):
            skip("cooldown")
            return None

        key = self._cache_key(r.model, cache_payload)
        if s.ai_cache_ttl_seconds > 0:
            row = self.db.execute(
                text(
                    "SELECT result FROM ai_response_cache WHERE organization_id = :o AND key_hash = :k "
                    "AND created_at > now() - make_interval(secs => :ttl)"
                ),
                {"o": self.org_id, "k": key, "ttl": s.ai_cache_ttl_seconds},
            ).scalar_one_or_none()
            if row is not None:
                self.cached = True
                cached = ProviderResult(**{**row, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0})
                self._record(r, "cached", cached)
                return cached

        limiter = RateLimiter(s.ai_org_calls_per_minute, 60)
        if not limiter.hit(f"ai-org:{self.org_id}"):
            skip("throttled")
            return None

        estimate = _estimate_cost(r.model, input_chars, max_output_tokens(r.provider, self.tier))
        budget = float(self.ent.features.get("ai_monthly_budget_usd", 0.5))
        if org_spend_this_month(self.db, self.org_id) + estimate > budget:
            skip("budget")
            return None
        if global_spend_this_month(self.db) + estimate > s.ai_global_monthly_budget_usd:
            skip("global_budget")
            return None

        provider = provider_for_model(r.model, self.tier)
        try:
            result = call(provider)
        except ProviderError as e:
            self._record(r, "error", error=e.code)
            if e.code == "ai.rate_limited":
                # Cuota agotada: se pausa el proveedor un rato (sin reintentos ni cambio a otro de pago).
                set_cooldown(self.db, r.provider, e.code)
            raise
        self._record(r, "ok", result)
        if s.ai_cache_ttl_seconds > 0:
            stored = {
                "text": result.text,
                "provider": result.provider,
                "model": result.model,
                "simulated": result.simulated,
            }
            self.db.execute(
                text(
                    "INSERT INTO ai_response_cache (organization_id, key_hash, model, result) "
                    "VALUES (:o, :k, :m, CAST(:r AS jsonb)) ON CONFLICT (organization_id, key_hash) "
                    "DO UPDATE SET result = EXCLUDED.result, created_at = now(), model = EXCLUDED.model"
                ),
                {"o": self.org_id, "k": key, "m": r.model, "r": json.dumps(stored)},
            )
        return result


def usage_by_agent(db: Session, org_id: uuid.UUID) -> list[dict[str, Any]]:
    """Consumo del mes por función/agente (solo de la organización actual, por RLS y filtro)."""
    rows = db.execute(
        select(
            AiUsageEvent.feature,
            AiUsageEvent.agent_id,
            func.count(),
            func.coalesce(func.sum(AiUsageEvent.input_tokens), 0),
            func.coalesce(func.sum(AiUsageEvent.output_tokens), 0),
            func.coalesce(func.sum(AiUsageEvent.cost_usd), 0),
        )
        .where(AiUsageEvent.organization_id == org_id, AiUsageEvent.created_at >= _month_start())
        .group_by(AiUsageEvent.feature, AiUsageEvent.agent_id)
        .order_by(AiUsageEvent.feature)
    ).all()
    return [
        {
            "feature": f,
            "agent_id": a,
            "requests": int(n),
            "input_tokens": int(ti),
            "output_tokens": int(to),
            "cost_usd": round(float(c), 6),
        }
        for f, a, n, ti, to, c in rows
    ]
