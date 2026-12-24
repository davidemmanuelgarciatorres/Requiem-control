"""Pláticas en vivo: BOOTHS oye a varias personas por el micrófono del teléfono y decide cuándo merece la pena hablar.

El teléfono manda el sonido a este servidor y el servidor lo pasa a la API en vivo de Gemini: así la clave no sale de
aquí y las herramientas las decide este código. No se guarda ni el audio ni lo que se dijo.
"""

import asyncio
import base64
import contextlib
import json
import logging
import time
from collections import deque
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, WebSocketException

from booths import clock
from booths.core.personality import talk_prompt
from booths.core.providers import ProviderError, simple_schema
from booths.security import audit, log_error
from booths.tools.registry import Risk, ToolContext, ToolError, decide

if TYPE_CHECKING:
    from booths.core.app import Core

log = logging.getLogger("booths")
MODEL = "gemini-4-live"  # sin tope diario publicado en el plan gratis; gemini-live-1 solo deja 20 al día
URL = "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
LONGEST = 3 * 3600  # nadie quiere descubrir mañana que el micrófono seguía abierto
QUIET = 15 * 60  # sin que nadie hable
LEAVE = "salir_de_la_platica"
# Puede hablar cualquiera de los presentes: solo lo que tampoco importa con el teléfono bloqueado.
TOOLS = ("calculate", "reminder_add")
RETRIES = 4


class Ended(Exception):
    """La plática terminó. El texto es lo que BOOTHS dice al irse."""


class Talk:
    def __init__(
        self, core: "Core", receive: Callable[[], Awaitable[bytes | None]], send: Callable[[bytes | dict[str, Any]], Awaitable[None]],
        *, locked: bool, actor: str,
    ) -> None:  # fmt: skip
        """`receive` da PCM de 16 kHz, o None cuando el teléfono cuelga. `send` lleva PCM de 24 kHz o avisos."""
        self.core, self.receive, self.send, self.locked, self.actor = core, receive, send, locked, actor
        self.audio: deque[bytes] = deque(maxlen=100)  # diez segundos: lo que dura una reconexión
        self.arrived = asyncio.Event()
        self.handle: str | None = None
        self.leaving = False  # Google avisó de que va a cortar: hay que reconectar
        self.speaking = False
        self.ready = False
        self.plain = False  # Google rechazó la configuración completa: se entra con lo mínimo
        self.said = ""
        self.why = "No consigo mantener la conexión con Google. Me salgo."
        self.heard = self.started = time.monotonic()

    async def run(self) -> None:
        secret = self.core.gemini_key()  # antes de nada: sin clave no hay plática
        audit(self.core.db, self.actor, "talk.started")
        reason = ""
        tasks = [asyncio.create_task(c) for c in (self._from_phone(), self._with_google(secret), self._watch())]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in done:
                if isinstance(e := t.exception(), Ended):
                    reason = str(e)
                elif e:
                    log.error("Fallo en la plática", exc_info=e)
                    log_error(self.core.db, "plática", type(e).__name__)
                    reason = "Algo falló y tuve que salirme."
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            audit(self.core.db, self.actor, "talk.ended", minutes=round((time.monotonic() - self.started) / 60, 1))
        with contextlib.suppress(Exception):  # quizá el teléfono ya colgó
            await self.send({"type": "fin", "reason": reason})

    async def _from_phone(self) -> None:
        while (data := await self.receive()) is not None:
            self.audio.append(data)
            self.arrived.set()
        raise Ended("")

    async def _watch(self) -> None:
        while True:
            await asyncio.sleep(5)
            now = time.monotonic()
            if now - self.started > LONGEST:
                raise Ended("Llevo tres horas escuchando. Me salgo; si hace falta, me vuelves a llamar.")
            if now - self.heard > QUIET:
                raise Ended("Aquí ya no habla nadie. Me salgo.")
            if self.core.settings.current.gemini_paid and self.core.costs.remaining() <= 0:
                raise Ended("Se acabó el presupuesto de hoy. Me salgo.")

    # --- Google ---
    def _setup(self) -> dict[str, Any]:
        s = self.core.settings.current
        system = talk_prompt(s.humor, s.talk_level, "" if self.locked else s.profile)
        local = clock.now().astimezone(clock.zone(s.timezone))
        system += f"\nAhora: {local:%Y-%m-%dT%H:%M} ({s.timezone}, día {local:%u} de la semana, 1=lunes)."
        if s.user_name and not self.locked:
            system += f" Tu usuario se llama {s.user_name}."
        own = [t for name in TOOLS if (t := self.core.tools.get(name))]
        functions = [
            {"name": d["name"], "description": d["description"], "behavior": "BLOCKING",
             "parameters": simple_schema(d["input_schema"])}
            for d in (t.definition() for t in own)
        ]  # fmt: skip
        functions.append({
            "name": LEAVE, "behavior": "BLOCKING",
            "description": "Deja de escuchar y sale de la plática. Úsala cuando te pidan que te vayas o que no escuches.",
        })  # fmt: skip
        if self.plain:
            system += (
                "\nAhora mismo no tienes herramientas. Si te piden que te vayas, di que toquen «Salir» en el teléfono."
            )
        base = len(system) // 3
        speech = {} if s.voice == "telefono" else {
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": s.voice}}}
        }  # fmt: skip
        setup: dict[str, Any] = {
            "model": f"models/{MODEL}",
            "generationConfig": {"responseModalities": ["AUDIO"], **speech},
            "systemInstruction": {"parts": [{"text": system}]},
        }
        if self.plain:
            return {"setup": setup}
        return {"setup": {
            **setup,
            "tools": [{"googleSearch": {}}, {"functionDeclarations": functions}],
            # Pausas algo largas: en una plática la gente se queda pensando a media frase.
            "realtimeInputConfig": {"automaticActivityDetection": {
                "endOfSpeechSensitivity": "END_SENSITIVITY_LOW", "prefixPaddingMs": 300, "silenceDurationMs": 1000}},
            # Cada turno vuelve a contar toda la ventana, y la cuota gratis es por minuto: de tres a cinco minutos de memoria.
            "contextWindowCompression": {"triggerTokens": str(base + 8_000),
                                         "slidingWindow": {"targetTokens": str(base + 4_000)}},
            "sessionResumption": {"handle": self.handle} if self.handle else {},
            "inputAudioTranscription": {}, "outputAudioTranscription": {},
        }}  # fmt: skip

    async def _with_google(self, secret: str) -> None:
        url = f"{self.core.config.gemini_live_url or URL}?key={quote(secret)}"
        fails = 0
        while True:
            began, self.leaving, self.speaking = time.monotonic(), False, False
            try:
                async with connect(url, max_size=None, open_timeout=15, close_timeout=3) as g:
                    await g.send(json.dumps(self._setup()))
                    async with asyncio.timeout(15):
                        while "setupComplete" not in json.loads(await g.recv()):
                            pass
                    if not self.ready:
                        self.ready = True
                        self.core.last_model_ok["plática"] = clock.iso()
                        self.core.last_trouble.pop("plática", None)
                        self.audio.clear()
                        await self.send({"type": "listo"})
                    up = asyncio.create_task(self._to_google(g))
                    try:
                        async for raw in g:
                            await self._message(g, json.loads(raw))
                            if self.leaving and not self.speaking:
                                break
                    finally:
                        up.cancel()
                        await asyncio.gather(up, return_exceptions=True)
                wait = 0.0 if self.leaving else 1.0
            except (WebSocketException, OSError, TimeoutError, ValueError) as e:
                wait = self._failure(e)
            if self.speaking:
                await self.send({"type": "turno"})
            # Un corte tras un buen rato es normal; varios seguidos, no.
            fails = 0 if time.monotonic() - began > 60 else fails + 1
            if fails > RETRIES or (not self.ready and fails > 1):
                raise Ended(self.why)
            await asyncio.sleep(wait)

    def _failure(self, e: Exception) -> float:
        """Traduce el fallo sin enseñar la dirección, que lleva la clave. Devuelve cuánto esperar antes de volver."""
        code, text = 0, ""
        if isinstance(e, ConnectionClosed) and e.rcvd:
            code, text = e.rcvd.code, e.rcvd.reason
        elif response := getattr(e, "response", None):
            code, text = response.status_code, (response.body or b"").decode(errors="replace")
        low = text.lower()
        log.warning("Plática: %s %s %s", type(e).__name__, code or "", text[:200])
        if any(w in low for w in ("api key", "api_key", "permission")) or code in (401, 403):
            raise Ended("Google no acepta la clave de Gemini.") from None
        if self.handle and "resum" in low:  # el enlace caducó: se empieza de cero
            self.handle = None
            return 0.5
        if code in (1007, 400) or (code == 1008 and "not found" in low):
            log_error(self.core.db, "plática", text[:300])
            if not self.plain and code != 1008:
                self.plain, self.handle = True, None
                return 0.0
            self.core.last_trouble["plática"] = f"Google no la aceptó: {text[:200]}"
            raise Ended(
                "Google no aceptó la plática en vivo. El detalle está en Sistemas, en Comprobar todo."
            ) from None
        if "quota" in low or "exhausted" in low or code == 429:
            if not self.ready:
                raise Ended("Se agotó la cuota de voz en vivo de Gemini. Prueba más tarde.") from None
            self.why = "Se agotó la cuota de voz en vivo de Gemini. Me salgo; más tarde se puede otra vez."
            return 20.0
        return 2.0

    async def _to_google(self, g: ClientConnection) -> None:
        with contextlib.suppress(ConnectionClosed):
            while True:
                await self.arrived.wait()
                self.arrived.clear()
                while self.audio:
                    data = base64.b64encode(self.audio.popleft()).decode()
                    await g.send(
                        json.dumps({"realtimeInput": {"audio": {"data": data, "mimeType": "audio/pcm;rate=16000"}}})
                    )

    async def _message(self, g: ClientConnection, m: dict[str, Any]) -> None:
        if u := m.get("usageMetadata"):
            self.core.costs.record(
                provider="gemini", model=MODEL, purpose="plática", run_id=None, input_tokens=u.get("promptTokenCount", 0),
                output_tokens=u.get("responseTokenCount", 0) + u.get("thoughtsTokenCount", 0))  # fmt: skip
        if (r := m.get("sessionResumptionUpdate")) and r.get("resumable") and r.get("newHandle"):
            self.handle = r["newHandle"]
        if "goAway" in m:
            self.leaving = True
        if call := m.get("toolCall"):
            answers = [await self._use(f) for f in call.get("functionCalls", [])]
            await g.send(json.dumps({"toolResponse": {"functionResponses": answers}}, ensure_ascii=False))
        c = m.get("serverContent") or {}
        if (c.get("inputTranscription") or {}).get("text"):
            self.heard = time.monotonic()
        for part in (c.get("modelTurn") or {}).get("parts", []):
            blob = part.get("inlineData") or {}
            if blob.get("mimeType", "").startswith("audio/") and len(pcm := base64.b64decode(blob.get("data", ""))) > 4:
                self.speaking = True
                self.heard = time.monotonic()
                await self.send(pcm)
        self.said += (c.get("outputTranscription") or {}).get("text") or ""
        if c.get("interrupted"):
            await self.send({"type": "calla"})
        if c.get("turnComplete") or c.get("interrupted"):
            if self.said.strip():
                await self.send({"type": "dijo", "text": self.said.strip()})
            self.said = ""
            if self.speaking:
                await self.send({"type": "turno"})
            self.speaking = False

    async def _use(self, f: dict[str, Any]) -> dict[str, Any]:
        name = str(f.get("name"))
        if name == LEAVE:
            raise Ended("Va. Los dejo.")
        return {"id": f.get("id"), "name": name, "response": await self._tool(name, f.get("args") or {})}

    async def _tool(self, name: str, raw: dict[str, Any]) -> dict[str, Any]:
        tool = self.core.tools.get(name) if name in TOOLS else None
        try:
            if not tool or not tool.handler:
                raise ToolError("Esa herramienta no está disponible en una plática.")
            args = tool.validate(raw)
            verdict = decide(tool, args, tainted=False, settings=self.core.settings.current, allowed_urls=set())
            if not verdict.allowed:
                raise ToolError(verdict.reason or "No permitido.")
            result = await asyncio.wait_for(tool.handler(ToolContext(self.core, "", None, ""), args), 20)
        except (ToolError, TimeoutError) as e:
            return {"error": str(e) or "Tardó demasiado."}
        except Exception as e:
            log.exception("Fallo en la herramienta %s", name)
            log_error(self.core.db, f"herramienta:{name}", type(e).__name__)
            return {"error": "Fallo interno."}
        if tool.risk is not Risk.READ:
            audit(self.core.db, "booths", "tool.hecha", tool=name, talk=True)
        return {"output": result}


async def talk(core: "Core", receive: Any, send: Any, *, locked: bool, actor: str) -> None:
    """Una plática entera. Los fallos previos se cuentan con la misma despedida."""
    try:
        await Talk(core, receive, send, locked=locked, actor=actor).run()
    except ProviderError as e:
        await send({"type": "fin", "reason": str(e)})
