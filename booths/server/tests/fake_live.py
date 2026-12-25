"""Imita la API en vivo de Gemini con su protocolo real (mensajes y nombres de su documentación).

Suelto (`python fake_live.py 8799`) contesta con un pitido a lo que oiga, y en el puerto siguiente imita la voz propia.
Así se prueba la app entera, en Robolectric y en el emulador.
"""

import array
import asyncio
import base64
import json
import math
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from websockets.asyncio.server import serve

TONE = array.array("h", (int(9000 * math.sin(2 * math.pi * 440 * i / 24000)) for i in range(24000))).tobytes()


def loud(pcm):
    a = array.array("h", pcm)
    return bool(a) and math.sqrt(sum(x * x for x in a) / len(a)) > 400


def speech(text="Son cuatro.", pcm=TONE):
    part = {"inlineData": {"mimeType": "audio/pcm;rate=24000", "data": base64.b64encode(pcm).decode()}}
    return [
        {"serverContent": {"inputTranscription": {"text": "¿cuánto es dos más dos?"}}},
        {"serverContent": {"modelTurn": {"parts": [part]}}},
        {"serverContent": {"outputTranscription": {"text": text}}},
        {"serverContent": {"turnComplete": True, "interactionStatus": "IDLE"},
         "usageMetadata": {"promptTokenCount": 900, "responseTokenCount": 25}},
    ]  # fmt: skip


class FakeLive:
    """`script`: qué hacer cada vez que alguien habla y se calla. Una lista de mensajes, o (código, motivo) para cortar."""

    def __init__(self, port=0):
        self.setups, self.answers, self.keys, self.heard, self.script, self.refuse = [], [], [], 0, [], []
        self.default = []
        self.reads = True  # si le mandan texto, ¿lo lee o lo contesta?
        self.loop = asyncio.new_event_loop()
        started = threading.Event()

        async def main():
            async with serve(self._session, "127.0.0.1", port, max_size=None) as server:
                self.url = f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}/live"
                started.set()
                await asyncio.get_running_loop().create_future()

        self.thread = threading.Thread(target=lambda: self.loop.run_until_complete(main()), daemon=True)
        self.thread.start()
        started.wait(5)

    async def _session(self, ws):
        self.keys.append(ws.request.path.partition("key=")[2])
        self.setups.append(json.loads(await ws.recv())["setup"])
        if self.refuse:
            await ws.close(*self.refuse.pop(0))
            return
        await ws.send(json.dumps({"setupComplete": {}}))
        await ws.send(json.dumps({"sessionResumptionUpdate": {"newHandle": f"h{len(self.setups)}", "resumable": True}}))
        talking, quiet = False, 0
        async for raw in ws:
            m = json.loads(raw)
            if "toolResponse" in m:
                self.answers += m["toolResponse"]["functionResponses"]
                for out in speech("Listo."):
                    await ws.send(json.dumps(out))
                continue
            if text := m["realtimeInput"].get("text"):
                for out in speech(text if self.reads else "Brasil, claro, y fue un partidazo."):
                    await ws.send(json.dumps(out).encode())
                continue
            audio = m["realtimeInput"]["audio"]
            assert audio["mimeType"] == "audio/pcm;rate=16000"
            pcm = base64.b64decode(audio["data"])
            if loud(pcm):
                talking, quiet = True, 0
                self.heard += 1
            elif talking:
                quiet += len(pcm) // 32
                if quiet >= 500:
                    talking, quiet = False, 0
                    step = self.script.pop(0) if self.script else self.default
                    if isinstance(step, tuple):
                        await ws.close(*step)
                        return
                    for out in step:
                        await ws.send(json.dumps(out).encode())  # Google manda JSON en mensajes binarios


class FakeVoice(BaseHTTPRequestHandler):
    """Lee cualquier texto con medio segundo de pitido, en eventos como los de Google."""

    def do_POST(self):
        self.rfile.read(int(self.headers["content-length"]))
        if self.path != "/v1beta/interactions":
            self.send_error(404)
            return
        delta = {"type": "audio", "data": base64.b64encode(TONE[:24000]).decode()}
        out = f"event: step.delta\ndata: {json.dumps({'index': 0, 'delta': delta, 'event_type': 'step.delta'})}\n\n".encode()
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("content-length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *_):
        pass


if __name__ == "__main__":
    fake = FakeLive(int(sys.argv[1]))
    voice = ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1]) + 1), FakeVoice)
    threading.Thread(target=voice.serve_forever, daemon=True).start()
    fake.default = speech()
    print("listo", fake.url, flush=True)
    fake.thread.join()
