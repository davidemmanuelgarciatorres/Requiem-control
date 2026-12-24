"""Núcleo: une todos los subsistemas y el planificador en segundo plano."""

import asyncio
import contextlib
import logging
import os
import time
from collections.abc import AsyncGenerator
from datetime import timedelta
from pathlib import Path

from booths import clock
from booths.config import Config
from booths.core.costs import BudgetExceeded, Costs
from booths.core.intent import Tier
from booths.core.limited import LimitedProvider
from booths.core.orchestrator import Orchestrator
from booths.core.providers import ClaudeProvider, CompatibleProvider, GeminiProvider, Provider, ProviderError
from booths.db import DB, Row, new_id
from booths.engines.agenda import Agenda
from booths.engines.knowledge import Knowledge
from booths.engines.memory import Memory
from booths.engines.planning import Planning
from booths.engines.research import Research
from booths.engines.search import Vectors
from booths.engines.workspace import Workspace
from booths.security import Sessions, Vault, log_error
from booths.settings import SettingsStore
from booths.tools import builtin
from booths.tools.registry import Registry

log = logging.getLogger("booths")
SECRET_NAMES = ("gemini_api_key", "anthropic_api_key", "compatible_api_key")
KEEP_BACKUPS = 7
TTS_MODEL = "gemini-3.8-flash-lite-tts"
VOICE_STYLE = "Español de México. Voz tranquila, segura y directa, relajada, con humor seco. Sin tono de locutor."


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
        self.knowledge = Knowledge(self.db, self.vectors, config.data_dir / "documents")
        self.planning = Planning(self.db)
        self.agenda = Agenda(self.db)
        self.research = Research(self.db, self.costs, self.settings, config.data_dir)
        self.workspace = Workspace(config.data_dir / "workspace")
        self.tools = Registry()
        builtin.register(self.tools)
        self._providers: dict[str, tuple[tuple[object, ...], Provider]] = {}
        self.last_model_ok: dict[str, str] = {}
        self.heartbeat: str | None = None
        self.last_trouble: dict[str, str] = {}
        self._voice_rest = 0.0
        self.orchestrator = Orchestrator(self)
        self._scheduler: asyncio.Task[None] | None = None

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

    def model_for(self, name: str, tier: Tier) -> str:
        s = self.settings.current
        if name == "gemini":
            return s.gemini_model
        if name == "compatible":
            return s.compatible_model
        return {"economy": s.model_economy, "standard": s.model_standard, "advanced": s.model_advanced}[tier]

    def candidates(self, tier: Tier) -> list[tuple[Provider, str]]:
        """Proveedores configurados en el orden del usuario; el modo limitado cierra siempre la lista."""
        out: list[tuple[Provider, str]] = []
        for name in dict.fromkeys(self.settings.current.provider_order):
            with contextlib.suppress(ProviderError):
                out.append((self.provider(name), self.model_for(name, tier)))
        return [*out, (LimitedProvider(self.settings), "reglas locales")]

    async def transcribe(self, wav: bytes) -> str:
        """Con Gemini. Sin él, el teléfono usa su reconocedor local."""
        provider = self.provider("gemini")
        assert isinstance(provider, GeminiProvider)
        model = self.settings.current.gemini_model
        tokens = 32 * len(wav) // 32_000 + 200  # Gemini cuenta 32 tokens por segundo; el WAV son 32 kB/s
        self.costs.affordable_output("gemini", model, tokens, 300, self.settings.current.run_budget)
        text, used_in, used_out = await provider.transcribe(model, wav)
        self.costs.record(provider="gemini", model=model, purpose="voz", run_id=None, input_tokens=used_in or tokens,
                          output_tokens=used_out, estimated=not used_in)  # fmt: skip
        return text

    async def speech(self, text: str) -> AsyncGenerator[bytes]:
        """Lee un texto con la voz de BOOTHS. Si no se puede, el teléfono usa la suya."""
        s = self.settings.current
        if s.voice == "telefono":
            raise ProviderError("Se usa la voz del teléfono.")
        if time.monotonic() < self._voice_rest:  # agotada la cuota, no se hace esperar al usuario en cada frase
            raise ProviderError("La voz propia está descansando: se acabó su cuota por ahora.")
        provider = self.provider("gemini")
        assert isinstance(provider, GeminiProvider)
        # Medido por arriba: se habla a unas 14 letras por segundo y Gemini cuenta 25 tokens por segundo.
        tokens_in, tokens_out = len(text) // 3 + 60, len(text) * 25 // 10 + 50
        if self.costs.affordable_output("gemini", TTS_MODEL, tokens_in, tokens_out, s.run_budget) < tokens_out:
            raise BudgetExceeded("El presupuesto no alcanza para leerlo con voz propia.")
        used, started = None, False
        try:
            async for piece in provider.speak(TTS_MODEL, text, s.voice, VOICE_STYLE):
                if isinstance(piece, tuple):
                    used = piece
                elif piece:
                    if not started:
                        started, self.last_model_ok["voz"] = True, clock.iso()
                        self.last_trouble.pop("voz", None)
                    yield piece
        except ProviderError as e:
            self.last_trouble["voz"] = str(e)
            if not started and e.retry_after is not None:
                self._voice_rest = time.monotonic() + max(e.retry_after, 60)
            elif not started and "cuota diaria" in str(e):
                self._voice_rest = time.monotonic() + 3600
            raise
        finally:
            if started:  # aunque el usuario lo calle a mitad, lo generado se cobra
                a, b = used if used and any(used) else (tokens_in, tokens_out)
                self.costs.record(provider="gemini", model=TTS_MODEL, purpose="voz propia", run_id=None, input_tokens=a,
                                  output_tokens=b, estimated=not (used and any(used)))  # fmt: skip
        if not started:
            raise ProviderError("Gemini no devolvió audio.")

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

    async def _forever(self) -> None:
        while True:
            await self.tick()
            await asyncio.sleep(self.config.scheduler_seconds)

    async def start(self) -> None:
        self.orchestrator.recover()
        self._scheduler = asyncio.create_task(self._forever())

    async def stop(self) -> None:
        if self._scheduler:
            self._scheduler.cancel()
            await asyncio.gather(self._scheduler, return_exceptions=True)
        await self.orchestrator.shutdown()
        self.db.close()
