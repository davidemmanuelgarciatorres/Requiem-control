"""Qué modelo de Gemini atiende cada cosa y cuáles descansan porque Google los limitó.

En el nivel gratuito cada modelo tiene su propia cuota. Por eso, cuando uno se agota o está saturado, no se hace
esperar al usuario: contesta el siguiente.
"""

import time
from collections.abc import Iterable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from booths.core.providers import ProviderError

# De más a menos capaz. Todos figuran como gratuitos en la tabla de precios de Google (consultada el 2026-12-24).
SMART = ("gemini-helium", "gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite")
# Órdenes de una sola acción, resúmenes: lo que importa es que sea rápido, y así se guarda la cuota de los buenos.
FAST = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-helium", "gemini-3.6-flash", "gemini-3.8-flash")
EARS = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-helium")
VOICES = ("gemini-3.8-flash-lite-tts", "gemini-3.8-flash-tts", "gemini-3.1-flash-tts-preview")

EFFORTS = ("minimal", "low", "medium", "high", "xhigh")
_LEVELS = {
    "gemini-helium": EFFORTS,
    "gemini-4-hydrogen": EFFORTS[1:],
    "gemini-3.8-flash": EFFORTS[1:4],
    "gemini-3.6-flash": EFFORTS[:4],
    "gemini-3.5-flash-lite": EFFORTS[:4],
    "gemini-3.1-flash-lite": EFFORTS[:4],
}


def effort_for(model: str, wanted: str) -> str | None:
    """El nivel de razonamiento más parecido que ese modelo admite: pedir otro es un error 400."""
    levels = _LEVELS.get(model)
    if not levels:
        return None
    i = EFFORTS.index(wanted) if wanted in EFFORTS else 2
    return min(levels, key=lambda x: abs(EFFORTS.index(x) - i))


class Rests:
    """Modelos que no conviene llamar todavía, y por qué. Solo en memoria: al reiniciar se vuelve a probar."""

    def __init__(self) -> None:
        self._until: dict[str, tuple[float, str]] = {}

    def note(self, model: str, e: "ProviderError") -> None:
        if e.rest:
            self._until[model] = (time.monotonic() + e.rest, str(e))

    def clear(self, model: str | None = None) -> None:
        if model is None:
            self._until.clear()
        else:
            self._until.pop(model, None)

    def awake(self, models: Iterable[str]) -> list[str]:
        return [m for m in models if self.left(m) <= 0]

    def left(self, model: str) -> float:
        return self._until.get(model, (0.0, ""))[0] - time.monotonic()

    def back(self, models: Iterable[str]) -> float | None:
        """Segundos hasta que vuelva el primero de los limitados; None si ninguno lo está."""
        left = [self.left(m) for m in models if m in self._until]
        return max(min(left), 0.0) if left else None

    def why(self, models: Iterable[str]) -> str:
        """El motivo del que antes vuelve."""
        resting = [self._until[m] for m in models if self.left(m) > 0]
        return min(resting)[1] if resting else ""
