"""Control económico: precios, presupuesto comprobado ANTES de cada llamada, registro y caché."""

import hashlib
import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from booths import clock
from booths.db import DB, Row, dumps
from booths.settings import SettingsStore

PRICES_DATE = "2026-12-10 (Claude) y 2026-12-24 (Gemini)"


@dataclass(frozen=True)
class Price:
    """USD por millón de tokens. Algunos modelos cobran más si la entrada supera un umbral."""

    input: float
    output: float
    cache_read: float
    long_from: int | None = None
    long_input: float = 0
    long_output: float = 0

    def cost(self, *, input_tokens: int, output_tokens: int, cache_read: int = 0, cache_write: int = 0) -> float:
        pin, pout, pread = self.input, self.output, self.cache_read
        if self.long_from is not None and input_tokens + cache_read + cache_write > self.long_from:
            pread = pread * self.long_input / pin
            pin, pout = self.long_input, self.long_output
        total = input_tokens * pin + output_tokens * pout + cache_read * pread + cache_write * pin * 1.25
        return total / 1_000_000


# Precios de lista de la API de Claude (consultados en la fecha de PRICES_DATE).
CLAUDE_PRICES: dict[str, Price] = {
    "claude-haiku-5-5": Price(0.10, 0.50, 0.01, 100_000, 0.50, 2.50),
    "claude-haiku-4-5": Price(1, 5, 0.10),
    "claude-sonnet-5-6": Price(2, 10, 0.10),
    "claude-sonnet-5-5": Price(2, 10, 0.20),
    "claude-opus-5-6": Price(4, 20, 0.20),
    "claude-opus-5-5": Price(4, 20, 0.40),
    "claude-fable-5-2": Price(8, 40, 0.20),
}
# Nivel de pago de Gemini. La respuesta no separa lo leído de caché, así que se cuenta todo como entrada normal.
GEMINI_PRICES: dict[str, Price] = {
    "gemini-2.5-flash-lite": Price(0.10, 0.40, 0.10),
    "gemini-3.1-flash-lite": Price(0.50, 1.50, 0.50),
    "gemini-3.5-flash-lite": Price(0.30, 2.50, 0.30),
    # Precio desde el 1 de enero de 2027; hasta entonces 3.8 y 3.6 Flash cuestan la mitad.
    "gemini-3.6-flash": Price(1.50, 7.50, 1.50),
    "gemini-3.8-flash": Price(1.50, 7.50, 1.50),
    "gemini-4-hydrogen": Price(1.50, 7.50, 1.50),
    "gemini-helium": Price(1.50, 7.50, 1.50),
    # Voz. El texto cuesta menos que el audio, pero se cuenta todo como audio para no quedarse corto.
    "gemini-4-live": Price(3, 12, 3),
    "gemini-3.8-flash-lite-tts": Price(1, 12, 1),  # estos dos, también desde 2027
    "gemini-3.8-flash-tts": Price(1, 18, 1),
    "gemini-3.1-flash-tts-preview": Price(1, 20, 1),
}
FREE = Price(0, 0, 0)
# Modelo sin precio conocido: se asume caro para que el presupuesto nunca se quede corto.
UNKNOWN_PRICE = Price(10, 50, 1)


class BudgetExceeded(Exception):
    pass


class Costs:
    def __init__(self, db: DB, settings: SettingsStore) -> None:
        self.db = db
        self.settings = settings
        self._reserved = 0.0

    def price(self, provider: str, model: str) -> Price:
        s = self.settings.current
        if provider == "compatible":
            return Price(s.compatible_price_in, s.compatible_price_out, s.compatible_price_in)
        if provider == "gemini":
            return GEMINI_PRICES.get(model, UNKNOWN_PRICE) if s.gemini_paid else FREE
        return CLAUDE_PRICES.get(model, UNKNOWN_PRICE)

    def _start(self, period: str) -> str:
        local = clock.now().astimezone(clock.zone(self.settings.current.timezone))
        local = local.replace(hour=0, minute=0, second=0, microsecond=0)
        return clock.iso(local.replace(day=1) if period == "month" else local)

    def spent(self, period: str) -> float:
        return float(self.db.value("SELECT COALESCE(SUM(cost),0) FROM usage WHERE ts>=?", self._start(period)))

    def remaining(self) -> float:
        s = self.settings.current
        return min(s.daily_budget - self.spent("day"), s.monthly_budget - self.spent("month")) - self._reserved

    def affordable_output(self, provider: str, model: str, input_tokens: int, wanted: int, run_left: float) -> int:
        """Cuántos tokens de salida caben en el presupuesto. Lanza BudgetExceeded si no alcanza para responder."""
        p = self.price(provider, model)
        if p.input == 0 and p.output == 0:
            return wanted
        left = min(self.remaining(), run_left)
        base = p.cost(input_tokens=0, cache_write=input_tokens, output_tokens=0)
        long = p.long_from is not None and input_tokens > p.long_from
        per_token = (p.long_output if long else p.output) / 1_000_000
        fits = int((left - base) / per_token) if per_token else wanted
        if fits < min(1024, wanted):
            raise BudgetExceeded(
                f"El presupuesto disponible (${max(left, 0):.4f}) no alcanza para esta llamada a {model}."
            )
        return min(wanted, fits)

    @contextmanager
    def reserve(self, provider: str, model: str, input_tokens: int, max_output: int) -> Iterator[float]:
        """Aparta el peor caso mientras la llamada está en curso, para que dos tareas no gasten lo mismo."""
        amount = self.price(provider, model).cost(input_tokens=0, cache_write=input_tokens, output_tokens=max_output)
        self._reserved += amount
        try:
            yield amount
        finally:
            self._reserved = max(0.0, self._reserved - amount)

    def record(
        self, *, provider: str, model: str, purpose: str, run_id: str | None, input_tokens: int, output_tokens: int,
        cache_read: int = 0, cache_write: int = 0, estimated: bool = False,
    ) -> float:  # fmt: skip
        cost = self.price(provider, model).cost(
            input_tokens=input_tokens, output_tokens=output_tokens, cache_read=cache_read, cache_write=cache_write
        )
        self.db.insert("usage", {
            "ts": clock.iso(), "run_id": run_id, "purpose": purpose, "provider": provider, "model": model,
            "input_tokens": input_tokens, "output_tokens": output_tokens, "cache_read": cache_read,
            "cache_write": cache_write, "cost": cost, "estimated": int(estimated),
        })  # fmt: skip
        return cost

    def summary(self) -> Row:
        s = self.settings.current
        month = self._start("month")
        day = self._start("day")
        agg = (
            "COUNT(*) AS requests, COALESCE(SUM(input_tokens+cache_read+cache_write),0) AS input_tokens, "
            "COALESCE(SUM(output_tokens),0) AS output_tokens, COALESCE(SUM(cost),0) AS cost, "
            "COALESCE(SUM(estimated),0) AS estimated"
        )
        return {
            "day": self.db.one(f"SELECT {agg} FROM usage WHERE ts>=?", day),
            "month": self.db.one(f"SELECT {agg} FROM usage WHERE ts>=?", month),
            "by_model": self.db.all(
                f"SELECT provider, model, {agg} FROM usage WHERE ts>=? GROUP BY provider, model ORDER BY cost DESC",
                month,
            ),
            "by_tool": self.db.all(
                "SELECT tool, COUNT(*) AS uses FROM actions WHERE created_at>=? GROUP BY tool ORDER BY uses DESC", month
            ),
            "budget": {"daily": s.daily_budget, "monthly": s.monthly_budget, "run": s.run_budget},
            "remaining": max(0.0, self.remaining()),
            "mode": s.mode,
            "cache_hits": self.db.value("SELECT COALESCE(SUM(hits),0) FROM cache"),
            "prices_date": PRICES_DATE,
        }

    # --- caché de resultados (búsquedas, páginas, resúmenes) ---
    @staticmethod
    def key(*parts: Any) -> str:
        return hashlib.sha256(dumps(parts).encode()).hexdigest()

    def cached(self, key: str) -> Any | None:
        row = self.db.one("SELECT value FROM cache WHERE key=? AND expires_at>?", key, clock.iso())
        if not row:
            return None
        self.db.run("UPDATE cache SET hits=hits+1 WHERE key=?", key)
        return json.loads(row["value"])

    def store(self, key: str, value: Any, *, hours: float) -> None:
        self.db.run(
            "INSERT INTO cache(key, value, expires_at) VALUES(?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, expires_at=excluded.expires_at",
            key, dumps(value), clock.iso(clock.now() + timedelta(hours=hours)),
        )  # fmt: skip
