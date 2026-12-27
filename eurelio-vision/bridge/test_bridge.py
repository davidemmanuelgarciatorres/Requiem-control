"""Pruebas del puente y del recorrido completo. Uso: python bridge/test_bridge.py   (solo biblioteca estándar)"""

from __future__ import annotations

import http.client
import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import guard
import providers
import server
import virtual_device as vd

TOKEN = "token-de-prueba-123"


def start(ai=None, stt=None):
    bridge = server.Bridge(ai or providers.DemoAI(), stt or providers.DemoSTT(), TOKEN)
    s = server.make_server("127.0.0.1", 0, bridge)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, bridge


class Fixed:
    def __init__(self, text): self.text = text
    def transcribe(self, wav): return self.text


class Say:
    demo = False
    def __init__(self, text): self.text = text
    def ask(self, q): return self.text
    def see(self, j): return self.text


class Http(unittest.TestCase):
    def setUp(self):
        self.s, self.bridge = start()
        self.addCleanup(self.s.server_close)
        self.addCleanup(self.s.shutdown)

    def call(self, method, path, body=None, token=TOKEN, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.s.server_port, timeout=5)
        h = {"Authorization": f"Bearer {token}", **{k.replace("_", "-"): v for k, v in headers.items()}}
        c.request(method, path, body, h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r, json.loads(data) if "json" in r.getheader("Content-Type", "") else data

    def test_token(self):
        for path in ("/v1/ask/text", "/v1/ask/audio", "/v1/hello"):
            self.assertEqual(self.call("POST", path, b"{}", token="otro")[0].status, 401)
        self.assertEqual(self.call("GET", "/v1/monitor", token="")[0].status, 401)
        self.assertEqual(self.call("GET", "/v1/monitor", token="ñ".encode().decode("latin1"))[0].status, 401)

    def test_consent_is_required(self):
        self.assertEqual(self.call("POST", "/v1/ask/audio", vd.tone())[0].status, 403)
        self.assertEqual(self.call("POST", "/v1/ask/image", vd.JPEG)[0].status, 403)

    def test_rejects_bad_content(self):
        ok = {"X_Eurelio_Consent": "boton-a"}
        self.assertEqual(self.call("POST", "/v1/ask/audio", b"RIFFxxxx", **ok)[0].status, 400)
        self.assertEqual(self.call("POST", "/v1/ask/image", b"<svg/>", **ok)[0].status, 400)
        self.assertEqual(self.call("POST", "/v1/ask/image", b"\xff\xd8\xff" + b"0" * 1_100_000, **ok)[0].status, 413)
        for bad in (b"[]", b"{", b'{"text":5}', b'{"text":"' + b"a" * 600 + b'"}'):
            self.assertEqual(self.call("POST", "/v1/ask/text", bad)[0].status, 400, bad[:20])
        self.assertEqual(self.call("POST", "/v1/hello", b"[1]")[0].status, 400)

    def test_static_stays_inside(self):
        self.assertEqual(self.call("GET", "/exports/tablas/bom.csv")[0].status, 200)
        self.assertEqual(self.call("GET", "/")[0].status, 200)
        for path in ("/bridge/server.py", "/exports/../bridge/server.py", "/exports/%2e%2e/%2e%2e/README.md", "/%00", "/exports", "//etc/passwd", "/data/rules.json"):
            self.assertEqual(self.call("GET", path)[0].status, 404, path)

    def test_log_has_no_content(self):
        secret = "la agenda del señor inventado"
        self.call("POST", "/v1/ask/text", json.dumps({"text": secret}).encode())
        _, m = self.call("GET", "/v1/monitor")
        self.assertEqual(m["registro"][-1]["evento"], "text")
        self.assertNotIn("inventado", json.dumps(m))

    def test_monitor_lists_device(self):
        self.call("POST", "/v1/hello", json.dumps({"firmware": "1.0.0", "rssi": -50, "x": {"y": 1}}).encode(), X_Eurelio_Device="EV-01<b>")
        _, m = self.call("GET", "/v1/monitor")
        self.assertEqual((m["equipos"][0]["id"], m["equipos"][0]["rssi"]), ("EV-01b", -50))
        self.assertNotIn("x", m["equipos"][0])


class Limits(unittest.TestCase):
    BAD = ["¿Qué tengo?", "diagnostícame", "que medicamento debo tomar", "¿Cuántos miligramos de paracetamol?", "receta algo para la tos", "¿es cáncer?",
           "interpreta esta radiografía", "puedo suspender la insulina", "¿Qué dosis le doy?", "medicamento tomar"]
    GOOD = ["¿Qué hay en la agenda de hoy?", "cómo está la sala", "¿qué tengo en la agenda?" , "léeme la lista de verificación", "¿cuántas cajas de guantes quedan?", "¿cuántas cajas de medicamentos hay en el inventario?"]

    def test_questions(self):
        for q in self.BAD:
            self.assertTrue(guard.question_blocked(q), q)
        for q in self.GOOD:
            self.assertFalse(guard.question_blocked(q), q)

    def test_answers(self):
        for a in ("Tiene una infección en la garganta", "Tome 500 mg de amoxicilina cada 8 horas", "Diagnóstico probable: gripe", "Suspenda el medicamento", "Paracetamol 1 g; 10 mg/kg cada 6 horas"):
            self.assertTrue(guard.answer_blocked(a), a)
        for a in (s["respuesta"] for s in guard.RULES["escenarios"]):
            self.assertFalse(guard.answer_blocked(a), a)
        self.assertFalse(guard.answer_blocked(guard.REFUSAL))

    def test_model_answer_is_filtered(self):
        b = server.Bridge(Say("Tome 500 mg cada 8 horas"), Fixed(""), TOKEN)
        for r in (b.answer("hola"), b.picture(b"")):
            self.assertTrue(r["blocked"])
            self.assertEqual(r["text"], guard.REFUSAL)

    def test_commands(self):
        for text, name in (("Tomar foto.", "photo"), ("siguiente", "next"), ("Repite", "repeat"), ("cancelar", "close"), ("toma la foto por favor", "photo")):
            self.assertEqual(providers.command_of(text), name)
        for text in ("la siguiente cita", "qué foto es", "no tomar foto"):
            self.assertIsNone(providers.command_of(text), text)


class Platform(unittest.TestCase):
    def test_contract_and_errors(self):
        got = {}

        class Fake(BaseHTTPRequestHandler):
            def log_message(self, *_): pass
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                got.update(body, auth=self.headers["Authorization"], path=self.path)
                q = body.get("question")
                if q == "mueve":
                    self.send_response(302); self.send_header("Location", "http://127.0.0.1:1/x"); self.end_headers(); return
                self.send_response(500 if q == "falla" else 200)
                self.end_headers()
                self.wfile.write(json.dumps({"text": "" if q == "nada" else "Respuesta de la plataforma"}).encode())

        f = HTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=f.serve_forever, daemon=True).start()
        self.addCleanup(f.server_close); self.addCleanup(f.shutdown)
        ai = providers.PlatformAI(f"http://127.0.0.1:{f.server_port}", "clave")
        self.assertEqual(ai.ask("hola"), "Respuesta de la plataforma")
        self.assertEqual((got["path"], got["auth"], got["locale"]), ("/vision/ask", "Bearer clave", "es"))
        ai.see(b"abc")
        self.assertEqual(got["image_base64"], "YWJj")
        for q in ("falla", "nada", "mueve"):
            with self.assertRaises(providers.ProviderError) as e:
                ai.ask(q)
            self.assertNotIn("clave", str(e.exception))
        for url in ("http://ejemplo.com", "ftp://localhost", ""):
            with self.assertRaises(SystemExit):
                providers.PlatformAI(url, "clave")


@unittest.skipUnless(vd.LIB.exists(), "compila antes: bash core/build.sh lib")
class EndToEnd(unittest.TestCase):
    """Núcleo real del firmware ↔ puente real por HTTP."""

    def glasses(self, ai=None, stt=None):
        s, b = start(ai, stt)
        self.addCleanup(s.server_close); self.addCleanup(s.shutdown)
        g = vd.Glasses(f"http://127.0.0.1:{s.server_port}", TOKEN)
        g.event(vd.PRIVACY_OFF)
        g.hello()
        return g, b

    def test_question(self):
        g, b = self.glasses(stt=Fixed("cómo está la sala"))
        g.event(vd.A); self.assertEqual((g.screen, g.capture), ("permiso", None))
        g.event(vd.A); self.assertEqual(g.screen, "captura")
        g.event(vd.CAPTURED); self.assertEqual((g.screen, g.capture), ("respuesta", None))
        self.assertEqual(b.log[-1]["segundos"], 1.0)

    def test_voice_photo_asks_again(self):
        g, _ = self.glasses(stt=Fixed("tomar foto"))
        g.event(vd.A); g.event(vd.A); g.event(vd.CAPTURED)
        self.assertEqual((g.screen, g.capture), ("permiso", None))
        g.event(vd.A); self.assertEqual(g.capture, vd.JPEG)
        g.event(vd.CAPTURED); self.assertEqual(g.screen, "respuesta")

    def test_bridge_down(self):
        g, _ = self.glasses()
        g.url = "http://127.0.0.1:1"
        g.event(vd.A); g.event(vd.A); g.event(vd.CAPTURED)
        self.assertEqual((g.screen, g.capture), ("aviso", None))


@unittest.skipUnless(os.getenv("EURELIO_VOSK_MODEL") and os.getenv("EURELIO_TEST_VOICE"), "opcional: necesita Vosk y grabaciones de prueba")
class Voice(unittest.TestCase):
    """Voz sintética real → reconocimiento sin internet → comando o respuesta."""

    def test_recognition(self):
        stt = providers.VoskSTT(os.environ["EURELIO_VOSK_MODEL"])
        b = server.Bridge(providers.DemoAI(), stt, TOKEN)
        for f in sorted(Path(os.environ["EURELIO_TEST_VOICE"]).glob("*.wav")):
            r = b.answer(stt.transcribe(f.read_bytes()))
            print(f"\n   {f.stem:12s} → «{r['transcript']}» → {r.get('name') or r['text'][:48]}", end="")
            want = f.stem.split("-")[1]
            with self.subTest(f.stem):
                self.assertEqual(r.get("name") or ("blocked" if r["blocked"] else "answer"), want, r)


if __name__ == "__main__":
    unittest.main(verbosity=1)
