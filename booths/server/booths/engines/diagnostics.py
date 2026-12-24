"""Diagnóstico honesto. Cuatro niveles, y ninguno se da por supuesto:

- implementada: el código existe, pero falta configurarla o nadie la ha probado.
- conectada: configurada y su servicio responde.
- operativa: se acaba de ejecutar de verdad y funcionó.
- error: debería funcionar y no lo hace.
"""

import asyncio
import shutil
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

from booths import clock
from booths.core.models import VOICES
from booths.core.providers import ProviderError
from booths.core.voice import READER
from booths.db import Row
from booths.engines.calc import calculate
from booths.engines.knowledge import tesseract, tesseract_langs
from booths.net import FetchError

if TYPE_CHECKING:
    from booths.core.app import Core

Result = tuple[str, str]


class Diagnostics:
    def __init__(self, core: "Core") -> None:
        self.core = core
        self.last: list[Row] = []

    async def run(self) -> list[Row]:
        checks: list[tuple[str, str, Callable[[], Awaitable[Result]]]] = [
            ("database", "Base de datos", self._database),
            ("memory", "Memoria", self._memory),
            ("semantic", "Búsqueda semántica", self._semantic),
            ("gemini", "Gemini", self._gemini),
            ("voice", "Voz propia", self._voice),
            ("talk", "Pláticas en vivo", self._talk),
            ("claude", "Claude", self._claude),
            ("compatible", "Modelo alternativo", self._compatible),
            ("limited", "Modo limitado", self._limited),
            ("research", "Investigación", self._research),
            ("ocr", "OCR local", self._ocr),
            ("tools", "Herramientas", self._tools),
            ("scheduler", "Planificador", self._scheduler),
            ("devices", "Dispositivos", self._devices),
            ("storage", "Espacio y copias", self._storage),
        ]

        async def one(id_: str, name: str, check: Callable[[], Awaitable[Result]]) -> Row:
            try:
                level, detail = await asyncio.wait_for(check(), 30)
            except TimeoutError:
                level, detail = "error", "No respondió en 30 segundos."
            except Exception as e:
                level, detail = "error", f"{type(e).__name__}: {e}"
            return {"id": id_, "name": name, "level": level, "detail": detail, "checked_at": clock.iso()}

        self.last = list(await asyncio.gather(*(one(*c) for c in checks)))
        return self.last

    async def _database(self) -> Result:
        db = self.core.db
        if (status := db.value("PRAGMA quick_check")) != "ok":
            return "error", f"Base dañada: {status}. Restaura una copia con «booths restore»."
        key = "_diagnostico"
        db.run("INSERT OR REPLACE INTO settings(key, value) VALUES(?, ?)", key, clock.iso())
        db.run("DELETE FROM settings WHERE key=?", key)
        return "operativa", f"Íntegra y con escritura. {db.path.stat().st_size / 1e6:.1f} MB."

    async def _memory(self) -> Result:
        memory = self.core.memory
        m = memory.save(kind="dato", subject="autoprueba zafiro", content="verificación interna zafiro cuarzo",
                        approved=True, source="diagnóstico")  # fmt: skip
        try:
            found = any(x["id"] == m["id"] for x in await memory.search("zafiro cuarzo"))
        finally:
            memory.delete(m["id"])
        if not found or memory.get(m["id"]):
            return "error", "No se pudo guardar, encontrar y borrar un recuerdo de prueba."
        return (
            "operativa",
            f"{len(memory.all('activa'))} recuerdos activos, {len(memory.all('pendiente'))} por aprobar.",
        )

    async def _semantic(self) -> Result:
        emb = self.core._embedder()
        if not emb:
            return "implementada", "Sin modelo de embeddings: se busca por palabras y parecido, no por significado."
        [v] = await emb[0].embed(emb[1], ["prueba"])
        return "operativa", f"{emb[1]}, {len(v)} dimensiones."

    async def _model(self, name: str) -> Result:
        try:
            provider = self.core.provider(name)
        except ProviderError as e:
            return "implementada", str(e)
        core = self.core
        order = core.gemini_models("economy") if name == "gemini" else core.models_for(name, "economy")
        awake = core.models_for(name, "economy")
        if not awake:
            return "error", f"Sin cuota por ahora en ninguno de sus {len(order)} modelos. {core.rests.why(order)}"
        model = awake[0]
        try:
            label = await provider.probe(model)  # type: ignore[attr-defined]
        except ProviderError as e:
            return "error", str(e)
        if resting := [m for m in order if m not in awake]:
            label += f" (descansan {', '.join(resting)}: {core.rests.why(resting)})"
        if ok := core.last_model_ok.get(name):
            return "operativa", f"{label}. Última respuesta: {clock.human(ok, core.settings.current.timezone)}."
        return "conectada", f"{label} responde. Todavía no ha contestado ningún mensaje desde que arrancó el servidor."

    async def _gemini(self) -> Result:
        return await self._model("gemini")

    def _spoken(self, key: str, idle: str) -> Result:
        """No se prueba sola: gastaría cuota. Cuenta la última vez que funcionó de verdad."""
        try:
            self.core.gemini_key()
        except ProviderError as e:
            return "implementada", str(e)
        if trouble := self.core.last_trouble.get(key):
            return "error", trouble
        if ok := self.core.last_model_ok.get(key):
            return "operativa", f"Última vez: {clock.human(ok, self.core.settings.current.timezone)}."
        return "implementada", idle

    async def _voice(self) -> Result:
        if self.core.settings.current.voice == "telefono":
            return "implementada", "Elegiste la voz del teléfono."
        level, detail = self._spoken("voz", "Lista. No ha hablado desde que arrancó el servidor.")
        rests, models = self.core.rests, (*VOICES, READER)
        if resting := [m for m in models if m not in rests.awake(models)]:
            detail += f" Descansan {len(resting)} de sus {len(models)} modelos de voz: {rests.why(resting)}"
        return level, detail

    async def _talk(self) -> Result:
        return self._spoken("plática", "Lista. No ha entrado en ninguna plática desde que arrancó el servidor.")

    async def _claude(self) -> Result:
        return await self._model("anthropic")

    async def _compatible(self) -> Result:
        return await self._model("compatible")

    async def _limited(self) -> Result:
        return ("operativa", "Órdenes básicas sin IA ni coste.") if calculate("2+2") == 4 else ("error", "Falla.")

    async def _research(self) -> Result:
        try:
            out = await self.core.research.search("Alan Turing", "general")
        except FetchError as e:
            return "error", str(e)
        if out["failures"]:
            return "conectada", "Con fallos: " + "; ".join(f"{f['source']}: {f['error']}" for f in out["failures"])
        note = " (resultado en caché de las últimas 24 h)" if out.get("cached") else ""
        return "operativa", f"{len(out['results'])} resultados de prueba{note}."

    async def _ocr(self) -> Result:
        if not tesseract():
            return "implementada", "Falta instalar Tesseract en el servidor. La app Android trae su propio OCR."
        langs = await asyncio.to_thread(tesseract_langs)
        if "spa" not in langs:
            return "conectada", "Tesseract instalado, sin el idioma español (tesseract-ocr-spa)."
        return "conectada", f"Tesseract con {', '.join(langs)}."

    async def _tools(self) -> Result:
        tools = self.core.tools.all()
        for t in tools:
            t.definition()
        rows = self.core.db.all(
            "SELECT tool, SUM(status='hecha') AS ok, SUM(status='fallida') AS bad FROM actions GROUP BY tool"
        )
        used, broken = len(rows), [r["tool"] for r in rows if r["bad"] and not r["ok"]]
        server = sum(t.runs_on == "server" for t in tools)
        detail = f"{server} del servidor y {len(tools) - server} del dispositivo; {used} usadas alguna vez."
        return (
            ("conectada", f"{detail} Nunca han funcionado: {', '.join(broken)}.") if broken else ("operativa", detail)
        )

    async def _scheduler(self) -> Result:
        beat = self.core.heartbeat
        if not beat:
            return "error", "No ha dado ninguna vuelta."
        age = (clock.now() - clock.parse(beat)).total_seconds()
        limit = max(120.0, self.core.config.scheduler_seconds * 3)
        return (
            ("operativa", f"Última vuelta hace {age:.0f} s.") if age < limit else ("error", f"Parado hace {age:.0f} s.")
        )

    async def _devices(self) -> Result:
        sessions = self.core.sessions.all()
        recent = [s for s in sessions if (clock.now() - clock.parse(s["last_seen"])).total_seconds() < 600]
        if not sessions:
            return "implementada", "Ningún dispositivo emparejado."
        return ("operativa" if recent else "conectada"), f"{len(sessions)} emparejados, {len(recent)} activos ahora."

    async def _storage(self) -> Result:
        free = shutil.disk_usage(self.core.config.data_dir).free / 1e9
        copies = sorted(self.core.backups.glob("booths-*.db"))
        if free < 0.5:
            return "error", f"Quedan {free:.1f} GB libres."
        if not copies:
            return "conectada", f"{free:.0f} GB libres. Aún no hay copias de seguridad."
        return "operativa", f"{free:.0f} GB libres. {len(copies)} copias; la última, {copies[-1].name}."
