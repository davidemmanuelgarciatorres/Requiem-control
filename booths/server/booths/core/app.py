"""Núcleo: une todos los subsistemas y el planificador en segundo plano."""

import asyncio
import contextlib
import logging
import os
from datetime import timedelta
from pathlib import Path

from booths import clock
from booths.config import Config
from booths.core.costs import GEMINI_PRICES, Costs
from booths.core.intent import Tier
from booths.core.learn import Learner
from booths.core.limited import LimitedProvider
from booths.core.models import EARS, FAST, SMART, Rests
from booths.core.orchestrator import Orchestrator
from booths.core.providers import ClaudeProvider, CompatibleProvider, GeminiProvider, Provider, ProviderError
from booths.core.voice import Voice
from booths.db import DB, Row, new_id
from booths.engines.agenda import Agenda
from booths.engines.knowledge import Knowledge
from booths.engines.memory import Memory
from booths.engines.past import Past
from booths.engines.planning import Planning
from booths.engines.research import Research
from booths.engines.search import Vectors
from booths.engines.weather import Weather
from booths.engines.workspace import Workspace
from booths.security import Sessions, Vault, log_error
from booths.settings import SettingsStore
from booths.tools import builtin
from booths.tools.registry import Registry

log = logging.getLogger("booths")
SECRET_NAMES = ("gemini_api_key", "anthropic_api_key", "compatible_api_key", "tavily_api_key")
KEEP_BACKUPS = 7


class Core:
    def __init__(self, config: Config) -> None:
        self.config = config
        config.data_dir.mkdir(parents=True, exist_ok=True)
        config.data_dir.chmod(0o700)
        self.images = config.data_dir / "images"
        self.images.mkdir(exist_ok=True)
        self.backups = config.data_dir / "backups"
        self.db = DB(config.data_dir / "booths.db")
        self.vault = Vault(self.db, config.data_dir, config.master_key)
        self.sessions = Sessions(self.db)
        self.settings = SettingsStore(self.db)
        self.costs = Costs(self.db, self.settings)
        self.vectors = Vectors(self.db, self._embedder)
        self.memory = Memory(self.db, self.vectors)
        self.weather = Weather()
        self.past = Past(self.db, self.at_home)
        self.knowledge = Knowledge(self.db, self.vectors, config.data_dir / "documents")
        self.planning = Planning(self.db)
        self.agenda = Agenda(self.db)
        self.research = Research(self.db, self.costs, self.settings, config.data_dir, web_url=config.tavily_url,
                                 web_key=lambda: self.vault.get("tavily_api_key"))  # fmt: skip
        self.workspace = Workspace(config.data_dir / "workspace")
        self.tools = Registry()
        builtin.register(self.tools)
        self._providers: dict[str, tuple[tuple[object, ...], Provider]] = {}
        self.last_model_ok: dict[str, str] = {}
        self.heartbeat: str | None = None
        self.last_trouble: dict[str, str] = {}
        self.rests = Rests()
        self.voice = Voice(self)
        self.orchestrator = Orchestrator(self)
        self.learner = Learner(self)
        self._scheduler: asyncio.Task[None] | None = None
        self._learning: asyncio.Task[None] | None = None

    # --- proveedores ---
    def gemini_key(self) -> str:
        secret = self.vault.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY")
        if not secret:
            raise ProviderError("Falta la clave de la API de Gemini.")
        return secret

    def provider(self, name: str) -> Provider:
        """Crea el cliente (o reutiliza el que hay mientras no cambie su configuración)."""
        s = self.settings.current
        key: tuple[object, ...]
        if name == "anthropic":
            secret = self.vault.get("anthropic_api_key") or os.environ.get("ANTHROPIC_API_KEY")
            if not secret:
                raise ProviderError("Falta la clave de la API de Claude.")
            key = (secret,)
        elif name == "gemini":
            secret = self.gemini_key()
            key = (secret,)
        elif name == "compatible":
            if not s.compatible_url or not s.compatible_model:
                raise ProviderError("No hay proveedor alternativo configurado.")
            secret = self.vault.get("compatible_api_key")
            key = (s.compatible_url, secret, s.compatible_vision)
        else:
            return LimitedProvider(self.settings)
        cached = self._providers.get(name)
        if cached and cached[0] == key:
            return cached[1]
        made: Provider
        if name == "anthropic":
            made = ClaudeProvider(str(secret), self.config.anthropic_base_url)
        elif name == "gemini":
            made = GeminiProvider(str(secret), self.config.gemini_base_url)
        else:
            made = CompatibleProvider(s.compatible_url, secret, vision=s.compatible_vision)
        self._providers[name] = (key, made)
        return made

    def gemini_models(self, tier: Tier, quick: bool = False) -> list[str]:
        """Los modelos que valen para esto, por orden de preferencia, descansen o no."""
        s = self.settings.current
        if s.gemini_brain != "auto":
            order = [s.gemini_brain, *SMART]
        elif quick or (s.gemini_paid and s.mode == "economico" and tier == "economy"):
            order = [*FAST]
        else:
            order = [*SMART]
        if s.gemini_paid:  # pagando, un cambio automático nunca sale más caro que lo elegido
            top = GEMINI_PRICES[order[0]]
            order = [m for m in order if (p := GEMINI_PRICES[m]).input <= top.input and p.output <= top.output]
        return list(dict.fromkeys(order))

    def models_for(self, name: str, tier: Tier, quick: bool = False) -> list[str]:
        s = self.settings.current
        if name == "gemini":
            return self.rests.awake(self.gemini_models(tier, quick))
        if name == "compatible":
            return [s.compatible_model]
        return [{"economy": s.model_economy, "standard": s.model_standard, "advanced": s.model_advanced}[tier]]

    def candidates(self, tier: Tier, quick: bool = False) -> list[tuple[Provider, str]]:
        """Modelos disponibles ahora, en el orden del usuario; el modo limitado cierra siempre la lista."""
        out: list[tuple[Provider, str]] = []
        for name in dict.fromkeys(self.settings.current.provider_order):
            with contextlib.suppress(ProviderError):
                provider = self.provider(name)
                out += [(provider, m) for m in self.models_for(name, tier, quick)]
        return [*out, (LimitedProvider(self.settings), "reglas locales")]

    def configured(self) -> str:
        """Quién contestaría, tenga o no cuota en este momento."""
        for name in self.settings.current.provider_order:
            with contextlib.suppress(ProviderError):
                return self.provider(name).name
        return "limitado"

    def at_home(self) -> bool:
        """¿Lo que se escriba se queda en el modelo propio, sin que otro pueda tomar el relevo, ni ahora ni luego?"""
        for name in self.settings.current.provider_order:
            with contextlib.suppress(ProviderError):
                if self.provider(name).name != "compatible":
                    return False
        return True

    async def transcribe(self, wav: bytes) -> str:
        """Con Gemini. Sin él, el teléfono usa su reconocedor local."""
        provider = self.provider("gemini")
        assert isinstance(provider, GeminiProvider)
        ears = EARS[:1] if self.settings.current.gemini_paid else EARS
        problem = ProviderError(self.rests.why(ears) or "Gemini no pudo escuchar.")
        for model in self.rests.awake(ears):
            tokens = 32 * len(wav) // 32_000 + 200  # Gemini cuenta 32 tokens por segundo; el WAV son 32 kB/s
            self.costs.affordable_output("gemini", model, tokens, 300, self.settings.current.run_budget)
            try:
                text, used_in, used_out = await provider.transcribe(model, wav)
            except ProviderError as e:
                self.rests.note(model, e)
                problem = e
                if e.whole:
                    break
                continue
            self.costs.record(provider="gemini", model=model, purpose="voz", run_id=None,
                              input_tokens=used_in or tokens, output_tokens=used_out, estimated=not used_in)  # fmt: skip
            return text
        raise problem

    def _embedder(self) -> tuple[CompatibleProvider, str] | None:
        s = self.settings.current
        if not s.compatible_url or not s.compatible_embeddings:
            return None
        return CompatibleProvider(s.compatible_url, self.vault.get("compatible_api_key")), s.compatible_embeddings

    # --- trabajos programados ---
    def create_job(self, title: str, prompt: str, at: str, repeat: str | None, max_cost: float) -> Row:
        if at <= clock.iso():
            raise ValueError("Esa hora ya pasó.")
        row = {"id": new_id(), "title": title, "prompt": prompt, "next_run": at, "repeat": repeat, "enabled": 1,
               "max_cost": max_cost, "last_run_id": None, "created_at": clock.iso()}  # fmt: skip
        self.db.insert("jobs", row)
        return row

    async def run_due_jobs(self) -> int:
        rows = self.db.all("SELECT * FROM jobs WHERE enabled=1 AND next_run<=?", clock.iso())
        for j in rows:
            # Primero se avanza la fecha: si algo falla, no se repite en bucle gastando dinero.
            tz = self.settings.current.timezone
            nxt = clock.iso(clock.advance(clock.parse(j["next_run"]), j["repeat"], tz)) if j["repeat"] else None
            self.db.update("jobs", j["id"], {"next_run": nxt, "enabled": int(nxt is not None)})
            run = await self.orchestrator.start(
                j["prompt"], kind="programado", actor="programador", max_cost=j["max_cost"], title=j["title"]
            )
            self.db.update("jobs", j["id"], {"last_run_id": run["id"]})
        return len(rows)

    # --- mantenimiento ---
    def backup(self) -> Path:
        """Copia consistente de la base de datos. No incluye master.key: sin ella las credenciales no se leen."""
        target = self.backups / f"booths-{clock.now():%Y%m%d-%H%M%S-%f}.db"
        self.db.backup(target)
        for old in sorted(self.backups.glob("booths-*.db"))[:-KEEP_BACKUPS]:
            old.unlink()
        return target

    def _daily(self) -> None:
        newest = max((p.stat().st_mtime for p in self.backups.glob("booths-*.db")), default=0)
        if clock.now().timestamp() - newest > 86_400:
            self.backup()
            self.db.run("DELETE FROM cache WHERE expires_at<?", clock.iso())
            month_ago = clock.iso(clock.now() - timedelta(days=90))
            self.db.run("DELETE FROM errors WHERE ts<?", month_ago)

    async def tick(self) -> None:
        """Una vuelta del planificador. Un fallo en una parte no detiene las demás."""

        async def vectors() -> None:
            await self.vectors.index_pending()

        async def reminders() -> None:
            self.agenda.fire_due(self.settings.current.timezone)

        async def expirations() -> None:
            self.orchestrator.expire()

        async def daily() -> None:
            await asyncio.to_thread(self._daily)

        async def jobs() -> None:
            await self.run_due_jobs()

        for part in (reminders, expirations, jobs, vectors, daily):
            try:
                await part()
            except Exception as e:
                log.warning("Planificador (%s): %s", part.__name__, e)
                log_error(self.db, f"planificador:{part.__name__}", f"{type(e).__name__}: {e}")
        self.heartbeat = clock.iso()

    def _learn(self) -> None:
        """Aparte del planificador: un modelo lento no puede retrasar un recordatorio."""

        async def review() -> None:
            try:
                await self.learner.review()
            except Exception as e:
                log.warning("Aprender: %s", e)
                log_error(self.db, "aprender", f"{type(e).__name__}: {e}")

        if self._learning is None or self._learning.done():
            self._learning = asyncio.create_task(review())

    async def _forever(self) -> None:
        while True:
            await self.tick()
            self._learn()
            await asyncio.sleep(self.config.scheduler_seconds)

    async def start(self) -> None:
        self.orchestrator.recover()
        self._scheduler = asyncio.create_task(self._forever())

    async def stop(self) -> None:
        for task in (self._scheduler, self._learning):
            if task:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        await self.orchestrator.shutdown()
        self.db.close()
