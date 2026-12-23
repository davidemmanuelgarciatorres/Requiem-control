import json
import sqlite3
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from booths.api import create_app
from booths.security import Vault


def test_everything_needs_pairing(core):
    app = create_app(core=core)
    with TestClient(app) as c:
        routes = [r for r in app.routes if getattr(r, "path", "").startswith("/api")]
        from booths.api import api

        for r in api.routes:
            path = r.path.replace("{id_}", "x").replace("{name}", "x").replace("{path:path}", "x")
            for method in r.methods - {"HEAD"}:
                assert c.request(method, path).status_code == 401, (method, path)
        assert c.get("/api/health").status_code == 200
        assert routes is not None


def test_pairing_code_is_single_use_and_rate_limited(core):
    with TestClient(create_app(core=core)) as c:
        code = core.sessions.new_code()
        assert c.post("/api/pair", json={"code": code[:4] + "-" + code[4:].lower(), "name": "A"}).status_code == 200
        assert c.post("/api/pair", json={"code": code, "name": "B"}).status_code == 403
        for _ in range(10):
            c.post("/api/pair", json={"code": "MALO", "name": "B"})
        r = c.post("/api/pair", json={"code": core.sessions.new_code(), "name": "B"})
        assert r.status_code == 403 and "Demasiados" in r.json()["detail"]


def test_web_cookie_needs_header_and_can_be_revoked(core):
    with TestClient(create_app(core=core)) as c:
        r = c.post(
            "/api/pair",
            json={"code": core.sessions.new_code(), "name": "Web", "web": True, "timezone": "Europe/Madrid"},
        )
        assert (
            "token" not in r.json()
            and "HttpOnly" in r.headers["set-cookie"]
            and "strict" in r.headers["set-cookie"].lower()
        )
        assert core.settings.current.timezone == "Europe/Madrid"
        assert c.get("/api/me").status_code == 200
        assert c.post("/api/projects", json={"title": "x"}).status_code == 403
        assert c.post("/api/projects", json={"title": "x"}, headers={"X-Booths": "1"}).status_code == 200
        core.sessions.revoke(r.json()["id"], "t")
        assert c.get("/api/me").status_code == 401


def test_secrets_never_come_back(client, core, tmp_path):
    secret = "sk-ant-valor-secreto-123"
    assert client.put("/api/secrets/anthropic_api_key", json={"value": secret}).status_code == 200
    assert client.put("/api/secrets/otra", json={"value": secret}).status_code == 404
    everything = client.get("/api/settings").text + client.get("/api/export").text + client.get("/api/audit").text
    assert secret not in everything and "anthropic_api_key" in client.get("/api/settings").json()["secrets"]
    assert secret.encode() not in core.backup().read_bytes()
    assert Vault(core.db, core.config.data_dir, None).get("anthropic_api_key") == secret
    assert (core.config.data_dir / "master.key").stat().st_mode & 0o777 == 0o600


def test_settings_validation(client):
    assert client.patch("/api/settings", json={"daily_budget": -1}).status_code == 422
    assert client.patch("/api/settings", json={"timezone": "Marte/Olympus"}).status_code == 422
    assert client.patch("/api/settings", json={"_x": 1}).status_code == 422
    assert client.patch("/api/settings", json={"trusted_tools": ["project_delete"]}).status_code == 422
    assert (
        client.patch("/api/settings", json={"trusted_tools": ["job_schedule"], "humor": "alto"}).json()["humor"]
        == "alto"
    )


def test_limited_mode_really_works_without_any_model(chat, core, client):
    assert client.get("/api/status").json()["limited"]
    assert chat.send("¿Cuánto es 15% de 230?")["message"]["text"] == "34.5."
    assert chat.send("Recuérdame llamar a Ana mañana a las 9")["message"]["text"].startswith("Hecho. Te aviso el")
    assert core.agenda.reminders()[0]["text"] == "llamar a Ana"
    chat.send("Recuerda que mi hermana se llama Lucía")
    assert "Lucía" in chat.send("¿Qué sabes de mi hermana?")["message"]["text"]
    chat.send("Crea una tarea: comprar tornillos")
    assert "comprar tornillos" in chat.send("mis tareas")["message"]["text"]
    assert "llamar a Ana" in chat.send("¿Qué tengo hoy?")["message"]["text"]
    assert "app del teléfono" in chat.send("Pon una alarma a las 7")["message"]["text"]
    assert "sin modelo de IA" in chat.send("Escribe un poema")["message"]["text"]
    assert "Ningún buscador respondió" in chat.send("investiga agujeros negros")["message"]["text"]
    assert client.get("/api/costs").json()["month"]["requests"] == 0


def test_diagnostics_do_not_lie(client, core, model, chat):
    d = {x["id"]: x for x in client.post("/api/diagnostics").json()}
    assert d["database"]["level"] == "operativa" and d["memory"]["level"] == "operativa"
    assert d["claude"]["level"] == "implementada" and d["research"]["level"] == "error"
    assert not core.memory.all()  # la autoprueba no deja rastro
    core.vault.set("anthropic_api_key", "clave-de-prueba")
    level = lambda: {x["id"]: x for x in client.post("/api/diagnostics").json()}["claude"]["level"]  # noqa: E731
    assert level() == "conectada"  # la clave vale, pero aún no ha respondido nada
    model.queue = ["Hola."]
    chat.send("Hola")
    assert level() == "operativa"


def test_crud_and_errors(client):
    p = client.post("/api/projects", json={"title": "Casa", "goal": "Pintar"}).json()
    t = client.post("/api/tasks", json={"title": "Lijar", "project_id": p["id"], "due": "2020-01-01T10:00"}).json()
    assert t["overdue"] and t["due"] == "2020-01-01T16:00:00.000000Z"
    assert client.patch(f"/api/tasks/{t['id']}", json={"status": "hecha"}).status_code == 200
    assert client.get(f"/api/projects/{p['id']}").json()["progress"] == 100
    assert client.get("/api/projects/nada").status_code == 409
    assert client.post("/api/documents", files={"file": ("a.txt", b"hola mundo")}).json()["status"] == "procesado"
    assert client.get("/api/documents", params={"q": "mundo"}).json()[0]["title"] == "a.txt"
    assert client.post("/api/events", json={"title": "x", "start": "mañana"}).status_code == 422
    assert client.delete("/api/memories/nada").status_code == 404
    r = client.get("/")
    assert "script-src 'self'" in r.headers["content-security-policy"]


def test_delete_conversation_removes_everything(client, chat, core):
    chat.send("hola")
    assert client.delete(f"/api/conversations/{chat.conversation}").status_code == 200
    assert core.db.value("SELECT COUNT(*) FROM messages") == 0 == core.db.value("SELECT COUNT(*) FROM runs")


def test_backup_and_restore(client, core, tmp_path):
    client.post("/api/memories", json={"subject": "a", "content": "original"})
    copy = core.backups / client.post("/api/backup").json()["file"]
    assert sqlite3.connect(copy).execute("SELECT content FROM memories").fetchone()[0] == "original"
    env = {"BOOTHS_DATA_DIR": str(tmp_path / "otro"), "PATH": ""}
    r = subprocess.run(
        [sys.executable, "-m", "booths.cli", "restore", str(copy)], env=env, capture_output=True, text=True
    )
    assert r.returncode == 0, r.stderr
    assert (
        sqlite3.connect(tmp_path / "otro/booths.db").execute("SELECT content FROM memories").fetchone()[0] == "original"
    )
    bad = tmp_path / "malo.db"
    sqlite3.connect(bad).execute("CREATE TABLE x(a)")
    assert subprocess.run(
        [sys.executable, "-m", "booths.cli", "restore", str(bad)], env=env, capture_output=True
    ).returncode


@pytest.mark.parametrize("bad", ["texto", "[1]"])
def test_malformed_json(client, bad):
    assert client.post("/api/chat", content=bad, headers={"content-type": "application/json"}).status_code == 422
    assert json.loads(client.get("/api/health").text)["name"] == "BOOTHS"


def test_only_the_device_that_asked_runs_its_local_action(core):
    with TestClient(create_app(core=core)) as c:
        phone, web = (
            {
                "Authorization": "Bearer "
                + c.post("/api/pair", json={"code": core.sessions.new_code(), "name": n}).json()["token"]
            }
            for n in ("Móvil", "Web")
        )
        body = {"text": "temporizador de 5 minutos", "capabilities": ["device_timer"]}
        run = c.post("/api/chat", json=body, headers=phone).json()
        while (run := c.get(f"/api/runs/{run['id']}", headers=phone).json())["status"] == "en_marcha":
            pass
        action = run["actions"][0]
        assert action["status"] == "dispositivo" and action["device"] == c.get("/api/me", headers=phone).json()["id"]

        url = f"/api/actions/{action['id']}/result"
        assert c.post(url, json={"ok": True}, headers=web).status_code == 409
        sent = []
        emit, core.orchestrator._emit = core.orchestrator._emit, lambda r, e: (sent.append(e), emit(r, e))
        assert c.post(url, json={"ok": True, "detail": "Puesto"}, headers=phone).status_code == 200
        # La pantalla tiene que enterarse: si no, la tarjeta se queda en «Ejecutando…».
        assert [e["action"]["status"] for e in sent if e["type"] == "action"] == ["hecha"]


def test_old_databases_are_upgraded(tmp_path):
    from booths.db import DB, MIGRATIONS

    path = tmp_path / "vieja.db"
    old = sqlite3.connect(path)
    old.executescript(MIGRATIONS[0] + "; PRAGMA user_version=1;")
    old.close()
    assert "device" in DB(path).conn.execute("SELECT * FROM runs").description[-1][0]


def test_patch_can_travel_as_post(client):
    p = client.post("/api/projects", json={"title": "x"}).json()
    r = client.post(f"/api/projects/{p['id']}", json={"title": "y"}, headers={"X-HTTP-Method-Override": "PATCH"})
    assert r.json()["title"] == "y"
    assert client.post(f"/api/projects/{p['id']}", headers={"X-HTTP-Method-Override": "DELETE"}).status_code == 405
