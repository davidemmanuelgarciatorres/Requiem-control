"""Puente de Eurelio Vision: une las gafas con la plataforma central y sirve el simulador.

    python bridge/server.py                    solo esta computadora o teléfono (http://localhost:8787)
    python bridge/server.py --host 0.0.0.0     también las gafas, en la misma red Wi-Fi de confianza

Solo usa la biblioteca estándar de Python (3.10 o más), así que corre también en Android con Termux.
El audio y las fotos se procesan en memoria y se descartan: nunca se escriben en disco ni en el registro.
"""

from __future__ import annotations

import argparse
import collections
import hmac
import io
import json
import mimetypes
import os
import secrets
import sys
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))

import guard  # noqa: E402
import providers  # noqa: E402

WEB = Path(__file__).resolve().parent.parent
LIMITS = {"/v1/ask/audio": 400_000, "/v1/ask/image": 1_000_000, "/v1/ask/text": 4_000, "/v1/hello": 4_000}
MAX_TEXT = 500
CONSENT = "boton-a"


class Bridge:
    def __init__(self, ai: providers.AI, stt: providers.STT, token: str):
        self.ai, self.stt, self.token = ai, stt, token
        self.devices: dict[str, dict] = {}
        self.log: collections.deque[dict] = collections.deque(maxlen=100)
        self.lock = threading.Lock()

    def note(self, device: str, event: str, **data) -> None:
        """Registro sin contenido: qué pasó y cuánto midió, nunca qué se dijo o se vio."""
        with self.lock:
            self.log.append({"hora": time.strftime("%H:%M:%S"), "equipo": device, "evento": event, **data})

    def seen(self, device: str, status: dict) -> None:
        clean = {k: status[k] for k in ("firmware", "rssi", "heap", "psram", "uptime_s", "camera") if isinstance(status.get(k), (str, int, float))}
        with self.lock:
            if len(self.devices) >= 20 and device not in self.devices:
                self.devices.pop(min(self.devices, key=lambda d: self.devices[d]["visto"]))
            self.devices[device] = {**{k: v[:40] if isinstance(v, str) else v for k, v in clean.items()}, "visto": time.time()}

    def answer(self, question: str) -> dict:
        if not question.strip():
            return self._text("No entendí. Intenta de nuevo, más cerca del micrófono.")
        if cmd := providers.command_of(question):
            return {"kind": "command", "name": cmd, "transcript": question}
        if "ayuda" in question.lower():
            return {**self._text(providers.HELP), "transcript": question}
        if guard.question_blocked(question):
            return {**self._text(guard.REFUSAL, blocked=True), "transcript": question}
        return {**self._checked(self.ai.ask(question)), "transcript": question}

    def picture(self, jpeg: bytes) -> dict:
        return self._checked(self.ai.see(jpeg))

    def _checked(self, text: str) -> dict:
        return self._text(guard.REFUSAL, blocked=True) if guard.answer_blocked(text) else self._text(text)

    def _text(self, text: str, blocked: bool = False) -> dict:
        text = " ".join(text.split())
        if len(text) > MAX_TEXT:
            text = text[: MAX_TEXT - 1].rsplit(" ", 1)[0] + "…"
        return {"kind": "answer", "text": text, "demo": self.ai.demo, "blocked": blocked}


def check_wav(data: bytes) -> float:
    """Duración en segundos; ValueError si no es el audio que graban las gafas."""
    try:
        with wave.open(io.BytesIO(data)) as w:
            if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, 16000):
                raise ValueError
            return w.getnframes() / w.getframerate()
    except (wave.Error, EOFError, RuntimeError):
        raise ValueError from None


class Handler(BaseHTTPRequestHandler):
    server_version = "EurelioVision/1"
    sys_version = ""
    protocol_version = "HTTP/1.1"
    timeout = 15
    unread = 0
    bridge: Bridge

    def log_message(self, *_args) -> None:  # el registro propio no guarda rutas ni direcciones
        pass

    def _send(self, code: int, body: bytes, kind: str, extra: dict | None = None) -> None:
        self.send_response(code)
        headers = {"Content-Type": kind, "Content-Length": str(len(body)), "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
                   "X-Frame-Options": "DENY", "Cache-Control": "no-store", **(extra or {})}
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _size(self) -> int:
        value = self.headers.get("Content-Length", "")
        return int(value) if value.isascii() and value.isdigit() and len(value) < 12 else -1

    def _json(self, code: int, data: object) -> None:
        if code >= 400:
            self.close_connection = True
            # Si se cierra con datos sin leer, el sistema corta la conexión y el cliente no alcanza a ver el motivo.
            if 0 < self.unread <= 1_200_000:
                self.rfile.read(self.unread)
        self._send(code, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8", {"Connection": "close"} if code >= 400 else None)

    def _authorized(self) -> bool:
        got = self.headers.get("Authorization", "")
        if hmac.compare_digest(got.encode(), f"Bearer {self.bridge.token}".encode()):
            return True
        self._json(401, {"error": "Token incorrecto"})
        return False

    def _device(self) -> str:
        name = self.headers.get("X-Eurelio-Device", "")
        return "".join(c for c in name if c.isalnum() or c == "-")[:16] or "sin-nombre"

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/health":
            return self._json(200, {"ok": True, "demo": self.bridge.ai.demo})
        if path == "/v1/monitor":
            if not self._authorized():
                return None
            now = time.time()
            with self.bridge.lock:
                devices = [{"id": k, **{x: y for x, y in v.items() if x != "visto"}, "hace_s": round(now - v["visto"])} for k, v in self.bridge.devices.items()]
                return self._json(200, {"equipos": devices, "registro": list(self.bridge.log)[-30:], "demo": self.bridge.ai.demo})
        if path.startswith("/v1/"):
            return self._json(404, {"error": "No existe"})
        return self._static(path)

    do_HEAD = do_GET

    def _static(self, path: str) -> None:
        """Solo dos cosas son públicas: la página del simulador y la carpeta exports."""
        name = unquote(path).lstrip("/")
        exports = WEB / "exports"
        target = WEB / "simulador.html" if name in ("", "index.html") else (WEB / name).resolve() if "\0" not in name else exports
        if not target.is_file() or not (target == WEB / "simulador.html" or target.is_relative_to(exports)):
            return self._send(404, "No existe".encode(), "text/plain; charset=utf-8")
        kind = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        return self._send(200, target.read_bytes(), kind + ("; charset=utf-8" if kind.startswith("text/") else ""))

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        self.unread = self._size()
        if path not in LIMITS:
            return self._json(404, {"error": "No existe"})
        if not self._authorized():
            return None
        size = self.unread
        if size < 0:
            return self._json(411, {"error": "Falta el tamaño"})
        if size > LIMITS[path]:
            return self._json(413, {"error": "Demasiado grande"})
        if path.startswith("/v1/ask/") and path != "/v1/ask/text" and self.headers.get("X-Eurelio-Consent") != CONSENT:
            return self._json(403, {"error": "Falta el permiso dado con el botón"})
        data = self.rfile.read(size)
        self.unread = 0
        if len(data) != size:
            self.close_connection = True
            return None
        device = self._device()
        try:
            return self._json(200, self._handle(path, data, device))
        except ValueError:
            return self._json(400, {"error": "Contenido inválido"})
        except providers.ProviderError as e:
            self.bridge.note(device, "error", detalle=str(e))
            return self._json(502, {"error": str(e)})

    def _handle(self, path: str, data: bytes, device: str) -> dict:
        b = self.bridge
        if path == "/v1/hello":
            status = json.loads(data)
            if not isinstance(status, dict):
                raise ValueError
            b.seen(device, status)
            return {"ok": True, "demo": b.ai.demo}
        start = time.monotonic()
        if path == "/v1/ask/audio":
            seconds = check_wav(data)
            result = b.answer(b.stt.transcribe(data))
            size = {"segundos": round(seconds, 1)}
        elif path == "/v1/ask/image":
            if not (data.startswith(b"\xff\xd8\xff") and data.rstrip(b"\0").endswith(b"\xff\xd9")):
                raise ValueError
            result = b.picture(data)
            size = {"kB": round(len(data) / 1024, 1)}
        else:
            text = json.loads(data).get("text") if data[:1] == b"{" else None
            if not isinstance(text, str) or len(text) > MAX_TEXT:
                raise ValueError
            result = b.answer(text)
            size = {"letras": len(text)}
        b.note(device, path.rsplit("/", 1)[1], **size, resultado=result.get("name") or ("bloqueada" if result.get("blocked") else "respuesta"),
               ms=round((time.monotonic() - start) * 1000))
        return result


def make_server(host: str, port: int, bridge: Bridge) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), type("BoundHandler", (Handler,), {"bridge": bridge}))
    server.daemon_threads = True
    return server


def main() -> None:
    p = argparse.ArgumentParser(description="Puente de Eurelio Vision")
    p.add_argument("--host", default="127.0.0.1", help="0.0.0.0 para que las gafas entren por Wi-Fi")
    p.add_argument("--port", type=int, default=8787)
    o = p.parse_args()
    token = os.getenv("EURELIO_TOKEN") or secrets.token_urlsafe(12)
    if len(token) < 12:
        raise SystemExit("EURELIO_TOKEN debe tener al menos 12 caracteres")
    bridge = Bridge(*providers.from_env(), token)
    server = make_server(o.host, o.port, bridge)
    print(f"Eurelio Vision · puente {'de DEMOSTRACIÓN (datos ficticios)' if bridge.ai.demo else 'conectado a la plataforma'}")
    print(f"  Simulador:  http://localhost:{o.port}\n  Token:      {token}")
    if o.host == "127.0.0.1":
        print("  Solo este equipo. Para las gafas agrega --host 0.0.0.0")
    else:
        print("  AVISO: cualquiera en esta red puede intentar entrar, y por http:// los datos viajan sin cifrar.\n  Úsalo solo en tu red y con datos ficticios.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nPuente cerrado")


if __name__ == "__main__":
    main()
