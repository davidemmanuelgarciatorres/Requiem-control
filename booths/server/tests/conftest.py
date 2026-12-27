"""Servidores falsos que hablan el protocolo real por HTTP: se prueba el SDK de verdad, no un sustituto."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from booths.api import create_app
from booths.config import Config
from booths.core.app import Core
from booths.net import FetchError, Page


class FakeModel:
    """Respuestas en cola. Cada una: texto, lista de bloques, o (código, mensaje) para simular un error."""

    def __init__(self):
        self.queue, self.requests, self.headers, self.delay = [], [], [], 0.0
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _json(self, code, body):
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path.startswith("/v1/models/"):
                    self._json(
                        200,
                        {
                            "type": "model",
                            "id": self.path.split("/")[-1],
                            "display_name": "Claude de prueba",
                            "created_at": "2026-01-01T00:00:00Z",
                        },
                    )
                else:
                    self._json(200, {"data": [{"id": "local-model"}]})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                fake.requests.append(body)
                fake.headers.append({k.lower(): v for k, v in self.headers.items()})
                time.sleep(fake.delay)
                if self.path.endswith("/embeddings"):
                    vec = lambda t: [float("coche" in t or "vehículo" in t), float("perro" in t), 0.1]  # noqa: E731
                    self._json(200, {"data": [{"index": i, "embedding": vec(t)} for i, t in enumerate(body["input"])]})
                    return
                item = fake.queue.pop(0) if fake.queue else "Sin guion."
                if isinstance(item, tuple):
                    self._json(item[0], {"type": "error", "error": {"type": "api_error", "message": item[1]}})
                    return
                if isinstance(item, dict) and "hang" in item:
                    time.sleep(item["hang"])
                    return
                if isinstance(item, dict) and "raw" in item:
                    self.send_response(200)
                    self.send_header("content-type", "text/event-stream")
                    self.end_headers()
                    self.wfile.write(item["raw"].encode())
                    return
                if isinstance(item, dict):
                    self._json(200, item["json"])
                    return
                blocks = [{"type": "text", "text": item}] if isinstance(item, str) else item
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.end_headers()
                (self._claude if self.path.endswith("/messages") else self._openai)(body, blocks)

            def _claude(self, body, blocks):
                def ev(kind, **data):
                    self.wfile.write(f"event: {kind}\ndata: {json.dumps({'type': kind, **data})}\n\n".encode())

                stop = next((b["stop"] for b in blocks if "stop" in b), None)
                blocks = [b for b in blocks if "type" in b]
                usage = {
                    "input_tokens": 1000,
                    "output_tokens": 1,
                    "cache_read_input_tokens": 500,
                    "cache_creation_input_tokens": 0,
                }
                ev(
                    "message_start",
                    message={
                        "id": "msg_1",
                        "type": "message",
                        "role": "assistant",
                        "content": [],
                        "model": body["model"],
                        "stop_reason": None,
                        "stop_sequence": None,
                        "usage": usage,
                    },
                )
                for i, b in enumerate(blocks):
                    if b["type"] == "text":
                        ev("content_block_start", index=i, content_block={"type": "text", "text": ""})
                        half = len(b["text"]) // 2
                        for part in (b["text"][:half], b["text"][half:]):
                            ev("content_block_delta", index=i, delta={"type": "text_delta", "text": part})
                    elif b["type"] == "thinking":
                        ev(
                            "content_block_start",
                            index=i,
                            content_block={"type": "thinking", "thinking": "", "signature": ""},
                        )
                        ev(
                            "content_block_delta",
                            index=i,
                            delta={"type": "signature_delta", "signature": b["signature"]},
                        )
                    else:
                        ev("content_block_start", index=i, content_block={**b, "input": {}})
                        ev(
                            "content_block_delta",
                            index=i,
                            delta={"type": "input_json_delta", "partial_json": json.dumps(b["input"])},
                        )
                    ev("content_block_stop", index=i)
                stop = stop or ("tool_use" if any(b["type"] == "tool_use" for b in blocks) else "end_turn")
                ev("message_delta", delta={"stop_reason": stop, "stop_sequence": None}, usage={"output_tokens": 200})
                ev("message_stop")

            def _openai(self, body, blocks):
                def ev(data):
                    self.wfile.write(f"data: {json.dumps(data)}\n\n".encode())

                calls = 0
                for b in blocks:
                    if b["type"] == "text":
                        ev({"choices": [{"index": 0, "delta": {"content": b["text"]}}]})
                    else:
                        args = json.dumps(b["input"])
                        ev(
                            {
                                "choices": [
                                    {
                                        "index": 0,
                                        "delta": {
                                            "tool_calls": [
                                                {
                                                    "index": calls,
                                                    "id": b["id"],
                                                    "extra_content": {"google": {"thought_signature": "firma"}},
                                                    "function": {"name": b["name"], "arguments": args[:3]},
                                                }
                                            ]
                                        },
                                    }
                                ]
                            }
                        )
                        ev(
                            {
                                "choices": [
                                    {
                                        "index": 0,
                                        "delta": {
                                            "tool_calls": [{"index": calls, "function": {"arguments": args[3:]}}]
                                        },
                                    }
                                ]
                            }
                        )
                        calls += 1
                ev({"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls" if calls else "stop"}]})
                ev({"choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": 20}})
                self.wfile.write(b"data: [DONE]\n\n")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


def use(name, id_="tu_1", **args):
    return {"type": "tool_use", "id": id_, "name": name, "input": args}


@pytest.fixture
def model(monkeypatch):
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    fake = FakeModel()
    yield fake
    fake.server.shutdown()


@pytest.fixture
def web():
    """Páginas de internet simuladas: dirección (o su principio) → contenido."""
    return {}


@pytest.fixture
def core(tmp_path, model, web):
    core = Core(
        Config(
            data_dir=tmp_path / "datos",
            anthropic_base_url=model.url,
            gemini_base_url=model.url + "/oai",
            gemini_live_url="ws://127.0.0.1:9/nadie",
            tavily_url="http://127.0.0.1:9",
            scheduler_seconds=3600,
        )
    )

    async def fetcher(url):
        for prefix, content in web.items():
            if url.startswith(prefix):
                data = json.dumps(content) if isinstance(content, dict) else content
                mime = "application/json" if isinstance(content, dict) else "text/html"
                return Page(url, mime, data.encode(), "utf-8")
        raise FetchError("sin conexión")

    core.research.fetcher = core.weather.fetcher = fetcher
    core.settings.update({"timezone": "America/Mexico_City"})
    return core


@pytest.fixture
def client(core):
    with TestClient(create_app(core=core)) as c:
        token = c.post("/api/pair", json={"code": core.sessions.new_code(), "name": "Prueba"}).json()["token"]
        c.headers["Authorization"] = f"Bearer {token}"
        yield c


@pytest.fixture
def claude(core):
    core.vault.set("anthropic_api_key", "clave-de-prueba")


@pytest.fixture
def gemini(client):
    assert client.put("/api/secrets/gemini_api_key", json={"value": "clave-de-prueba"}).status_code == 200


class Chat:
    def __init__(self, client):
        self.client, self.conversation = client, None

    def send(self, text, **extra):
        body = {"text": text, "conversation_id": self.conversation, **extra}
        r = self.client.post("/api/chat", json=body)
        if r.status_code != 200:
            return r
        self.conversation = r.json()["conversation_id"]
        return self.settle(r.json()["id"])

    def settle(self, run_id):
        for _ in range(500):
            run = self.client.get(f"/api/runs/{run_id}").json()
            if run["status"] != "en_marcha":
                return run
            time.sleep(0.01)
        raise AssertionError("la tarea no termina")

    def decide(self, run, approve):
        a = next(a for a in run["actions"] if a["status"] == "pendiente")
        r = self.client.post(f"/api/actions/{a['id']}/decision", json={"approve": approve})
        assert r.status_code == 200, r.text
        return self.settle(run["id"])


@pytest.fixture
def chat(client):
    return Chat(client)
