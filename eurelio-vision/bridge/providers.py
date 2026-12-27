"""De dónde salen las respuestas y las transcripciones.

EURELIO_AI=demo (predeterminado)      respuestas ficticias, sin red ni costo
EURELIO_AI=platform                   reenvía a la plataforma médica central (EURELIO_PLATFORM_URL y _TOKEN)
EURELIO_STT=demo (predeterminado)     ignora el audio y usa una frase ficticia
EURELIO_STT=vosk                      reconoce la voz en esta computadora, sin internet (EURELIO_VOSK_MODEL)
"""

from __future__ import annotations

import base64
import io
import itertools
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import wave
from typing import Protocol

from guard import RULES, _plain


class ProviderError(Exception):
    """El mensaje es apto para mostrarse; nunca incluye claves."""


class AI(Protocol):
    demo: bool

    def ask(self, question: str) -> str: ...
    def see(self, jpeg: bytes) -> str: ...


class STT(Protocol):
    def transcribe(self, wav: bytes) -> str: ...


HELP: str = RULES["ayuda"]


class DemoAI:
    demo = True

    def ask(self, question: str) -> str:
        words = _plain(question)
        for s in RULES["escenarios"]:
            if any(k in words for k in s["claves"]):
                return s["respuesta"]
        return "Respuesta de demostración. " + HELP

    def see(self, jpeg: bytes) -> str:
        return f"Foto recibida ({len(jpeg) / 1024:.0f} kB) y borrada. Descripción ficticia: mesa de trabajo con una caja azul."


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):  # el token no debe seguir a otro servidor
        return None


class PlatformAI:
    """Contrato: POST {URL}/vision/ask con {"question"} o {"image_base64"} → {"text": "..."}"""

    demo = False

    def __init__(self, url: str, token: str):
        parts = urllib.parse.urlsplit(url)
        local = parts.hostname in ("localhost", "127.0.0.1", "::1")
        if parts.scheme != "https" and not (parts.scheme == "http" and local):
            raise SystemExit("EURELIO_PLATFORM_URL debe empezar con https://")
        if not token:
            raise SystemExit("Falta EURELIO_PLATFORM_TOKEN")
        self.url, self.token = url.rstrip("/"), token
        self.opener = urllib.request.build_opener(_NoRedirect)

    def _post(self, body: dict) -> str:
        req = urllib.request.Request(self.url + "/vision/ask", json.dumps({**body, "locale": "es"}).encode(),
                                     {"Content-Type": "application/json", "Authorization": f"Bearer {self.token}"})
        try:
            with self.opener.open(req, timeout=20) as r:
                text = json.loads(r.read(65536)).get("text")
        except urllib.error.HTTPError as e:
            raise ProviderError(f"La plataforma respondió {e.code}") from None
        except (urllib.error.URLError, TimeoutError, ValueError, AttributeError):
            raise ProviderError("No se pudo hablar con la plataforma") from None
        if not isinstance(text, str) or not text.strip():
            raise ProviderError("La plataforma envió una respuesta vacía")
        return text.strip()

    def ask(self, question: str) -> str:
        return self._post({"question": question})

    def see(self, jpeg: bytes) -> str:
        return self._post({"image_base64": base64.b64encode(jpeg).decode()})


class DemoSTT:
    def __init__(self) -> None:
        self._next = itertools.cycle(RULES["frases"])

    def transcribe(self, wav: bytes) -> str:
        return next(self._next)


class VoskSTT:
    VOCABULARY = ("tomar foto", "toma una foto", "siguiente", "continuar", "repetir", "repite", "cerrar", "salir", "cancelar", "nueva pregunta", "ayuda")

    def __init__(self, path: str):
        try:
            import vosk
        except ImportError:
            raise SystemExit("Falta vosk: pip install vosk") from None
        if not os.path.isdir(path):
            raise SystemExit("EURELIO_VOSK_MODEL debe ser la carpeta de un modelo de Vosk")
        vosk.SetLogLevel(-1)
        self._vosk, self._model = vosk, vosk.Model(path)

    def transcribe(self, wav: bytes) -> str:
        text = self._run(wav)
        # Una frase corta que no se entendió como comando se vuelve a oír con el vocabulario reducido a los comandos.
        if not command_of(text) and len(text.split()) <= 3:
            again = self._run(wav, json.dumps([*self.VOCABULARY, "[unk]"], ensure_ascii=False))
            if command_of(again):
                return again
        return text

    def _run(self, wav: bytes, *grammar: str) -> str:
        with wave.open(io.BytesIO(wav)) as w:
            rec = self._vosk.KaldiRecognizer(self._model, w.getframerate(), *grammar)
            rec.AcceptWaveform(w.readframes(w.getnframes()))
        return json.loads(rec.FinalResult()).get("text", "")


def command_of(text: str) -> str | None:
    plain = _plain(text).strip(" .,;:!?¿¡")
    return next((name for name, p in ((c["nombre"], c["patron"]) for c in RULES["comandos"]) if re.match(p, plain)), None)


def from_env() -> tuple[AI, STT]:
    ai_name, stt_name = os.getenv("EURELIO_AI", "demo"), os.getenv("EURELIO_STT", "demo")
    if ai_name not in ("demo", "platform") or stt_name not in ("demo", "vosk"):
        raise SystemExit("EURELIO_AI admite demo o platform; EURELIO_STT admite demo o vosk")
    ai: AI = PlatformAI(os.getenv("EURELIO_PLATFORM_URL", ""), os.getenv("EURELIO_PLATFORM_TOKEN", "")) if ai_name == "platform" else DemoAI()
    return ai, VoskSTT(os.getenv("EURELIO_VOSK_MODEL", "")) if stt_name == "vosk" else DemoSTT()
