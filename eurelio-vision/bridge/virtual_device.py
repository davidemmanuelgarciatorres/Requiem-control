"""Gafas virtuales: el núcleo real del firmware (compilado para esta máquina) con entradas ficticias y el puente real.

    bash core/build.sh lib && python bridge/virtual_device.py --token <token del puente> [--wav voz.wav]
"""

from __future__ import annotations

import argparse
import ctypes
import io
import json
import math
import struct
import urllib.request
import wave
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent / "core" / "build" / "libeucore.so"
SCREENS = ["arranque", "espera", "permiso", "captura", "enviando", "respuesta", "privado", "aviso", "prueba", "config"]
A, B, PRIVACY_ON, PRIVACY_OFF, LINK_UP, LINK_DOWN, CAPTURED, CAPTURE_FAIL, SEND_FAIL, TEST_DISPLAY, REQ_AUDIO, REQ_PHOTO, NEXT, CLOSE, REPEAT = range(1, 16)
START_AUDIO, STOP_AUDIO, TAKE_PHOTO, SEND, DISCARD = range(1, 6)
COMMANDS = {"photo": REQ_PHOTO, "ask": REQ_AUDIO, "next": NEXT, "repeat": REPEAT, "close": CLOSE}


def tone(seconds: float = 1.0) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", ""))
        n = int(16000 * seconds)
        w.writeframes(struct.pack(f"<{n}h", *(int(8000 * math.sin(i * 2 * math.pi * 440 / 16000)) for i in range(n))))
    return out.getvalue()


JPEG = b"\xff\xd8\xff\xe0\x00\x04EU" + b"\0" * 2000 + b"\xff\xd9"  # imagen ficticia


class Glasses:
    def __init__(self, url: str, token: str, lib: Path = LIB):
        self.c = ctypes.CDLL(str(lib))
        self.c.eu_framebuffer.restype = ctypes.POINTER(ctypes.c_uint8 * 256)
        self.url, self.token, self.now = url, token, 0
        self.capture: bytes | None = None
        self.voice = tone()
        while self.c.eu_next_action():
            pass
        self.c.eu_init(0)
        self.wait(2000)

    @property
    def screen(self) -> str:
        return SCREENS[self.c.eu_screen()]

    def wait(self, ms: int) -> None:
        self.now += ms
        self.c.eu_tick(self.now)

    def event(self, e: int) -> None:
        self.now += 10
        self.c.eu_event(e, self.now)
        while a := self.c.eu_next_action():
            if a in (START_AUDIO, TAKE_PHOTO):
                assert self.c.eu_capture_allowed() and self.c.eu_led(), "captura sin permiso"
                self.capture = self.voice if a == START_AUDIO else JPEG
            elif a == DISCARD:
                self.capture = None
            elif a == SEND:
                self._send()

    def _post(self, path: str, kind: str, body: bytes) -> dict:
        req = urllib.request.Request(self.url + path, body, {"Content-Type": kind, "Authorization": f"Bearer {self.token}", "X-Eurelio-Device": "EV-VIRTUAL", "X-Eurelio-Consent": "boton-a"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read())

    def hello(self) -> None:
        self._post("/v1/hello", "application/json", json.dumps({"firmware": "virtual", "camera": "ficticia"}).encode())
        self.event(LINK_UP)

    def _send(self) -> None:
        body, self.capture = self.capture, None
        try:
            r = self._post("/v1/ask/image" if self.c.eu_kind() == 2 else "/v1/ask/audio", "application/octet-stream", body)
        except OSError:
            return self.event(SEND_FAIL)
        if r["kind"] == "command":
            return self.event(COMMANDS[r["name"]])
        self.c.eu_answer(r["text"].encode(), int(r["demo"]), self.now)
        return None

    def picture(self) -> str:
        fb = self.c.eu_framebuffer().contents
        on = lambda x, y: fb[(y >> 3) * 64 + x] >> (y & 7) & 1  # noqa: E731
        return "\n".join("".join(" ▀▄█"[on(x, y) + 2 * on(x, y + 1)] for x in range(64)) for y in range(0, 32, 2))


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--url", default="http://127.0.0.1:8787")
    p.add_argument("--token", required=True)
    p.add_argument("--wav", type=Path)
    o = p.parse_args()
    g = Glasses(o.url, o.token)
    if o.wav:
        g.voice = o.wav.read_bytes()
    g.event(PRIVACY_OFF)
    g.hello()
    for label, e in (("Botón A: preguntar", A), ("Botón A: doy permiso", A)):
        g.event(e)
        print(f"\n{label} → {g.screen}\n{g.picture()}")
    if g.screen == "captura":
        g.event(CAPTURED)
        print(f"\nCaptura enviada → {g.screen}\n{g.picture()}")
    while g.screen == "respuesta":
        g.event(A)
        print(f"\nBotón A: siguiente → {g.screen}\n{g.picture()}")


if __name__ == "__main__":
    main()
