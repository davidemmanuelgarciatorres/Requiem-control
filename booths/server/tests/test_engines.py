import asyncio
import io
import shutil
import zipfile
from datetime import timedelta

import pytest

from booths import clock
from booths.core.intent import asks_to_remember, choose_tier
from booths.core.limited import parse_when
from booths.engines.calc import CalcError, calculate
from booths.engines.planning import PlanError
from booths.engines.workspace import WorkspaceError
from booths.net import FetchError, check_url, public_address

run = asyncio.run


@pytest.mark.parametrize(("expr", "value"), [("(3+4)*2^3", 56), ("0.1+0.2", 0.3), ("sqrt(16)/2", 2), ("7//2", 3)])
def test_calc(expr, value):
    assert calculate(expr) == value


@pytest.mark.parametrize("expr", ["__import__('os')", "9**9**9", "1/0", "(1).real", "sqrt(-1)", "a+1", "", "'a'*9"])
def test_calc_rejects(expr):
    with pytest.raises(CalcError):
        calculate(expr)


def test_tiers_and_consent():
    assert choose_tier("hola", "economico") == "economy"
    assert choose_tier("analiza esto", "economico") == "economy"
    assert choose_tier("analiza esto", "equilibrado") == "standard"
    assert asks_to_remember("Recuerda que soy alérgico") and not asks_to_remember("¿qué hora es?")
    assert not asks_to_remember("Recuérdame llamar mañana")


@pytest.mark.parametrize(("text", "expected", "rest"), [
    ("llamar a Ana mañana a las 9", "2026-05-06 09:00", "llamar a Ana"),
    ("en 20 minutos sacar la ropa", "2026-05-05 14:20", "sacar la ropa"),
    ("pagar el viernes a las 5 de la tarde", "2026-05-08 17:00", "pagar"),
    ("salir a las 5", "2026-05-05 17:00", "salir"),
    ("salir a las 13", "2026-05-06 13:00", "salir"),
    ("reunión mañana", "2026-05-06 09:00", "reunión"),
    ("comer a las 2 y media de la tarde", "2026-05-05 14:30", "comer"),
])  # fmt: skip
def test_parse_when(text, expected, rest):
    now = clock.parse("2026-05-05T14:00:00").replace(tzinfo=clock.zone("America/Mexico_City"))  # martes
    when, left = parse_when(text, now)
    assert when.strftime("%Y-%m-%d %H:%M") == expected and left == rest


def test_memory_search_conflict_and_real_delete(core):
    m = core.memory
    a = m.save(kind="dato", subject="ciudad", content="Vive en Puebla", approved=True, source="t")
    b = m.save(kind="dato", subject="ciudad", content="Vive en Oaxaca", approved=True, source="t")
    assert b["conflicts"] == [a["id"]]
    m.save(kind="dato", subject="robótica", content="Le interesan los brazos robóticos", approved=True, source="t")
    assert run(m.search("robots"))[0]["subject"] == "robótica"
    assert m.delete(a["id"]) and m.get(b["id"])["conflicts"] == []
    assert not run(m.search("Puebla"))
    assert core.db.value("SELECT COUNT(*) FROM memories_fts") == 2


def test_semantic_search_when_embeddings_exist(core, model):
    core.settings.update({"compatible_url": model.url + "/oai", "compatible_embeddings": "emb"})
    core.memory.save(kind="dato", subject="garaje", content="Tiene un vehículo rojo", approved=True, source="t")
    core.memory.save(kind="dato", subject="mascota", content="Tiene un perro", approved=True, source="t")
    assert run(core.vectors.index_pending()) == 2
    assert run(core.memory.search("coche"))[0]["subject"] == "garaje"  # sinónimo, no palabra


def test_plan_dependencies_schedule_and_report(core):
    p = core.planning.create_project("Robot", "Brazo", [
        {"title": "Diseñar", "estimate_hours": 3}, {"title": "Comprar", "depends_on": [1]},
        {"title": "Montar", "depends_on": [2], "priority": 1, "estimate_hours": 1},
    ])  # fmt: skip
    a, b, c = p["tasks"]
    assert [t["title"] for t in core.planning.next_actions(p["id"])] == ["Diseñar"]
    with pytest.raises(PlanError, match="círculo"):
        core.planning.add_dependency(a["id"], c["id"])
    with pytest.raises(PlanError):
        core.planning.update_task(b["id"], status="hecha")
    core.planning.update_task(a["id"], status="hecha")
    rep = core.planning.report(p["id"])
    assert rep["progress"] == 33 and rep["next"] == ["Comprar"] and rep["obstacles"][0]["title"] == "Montar"
    plan = core.planning.schedule(p["id"], "2026-05-08T12:00:00Z", 2, "UTC")  # viernes
    assert [(x["title"], x["from"], x["assumed_estimate"]) for x in plan] == [
        ("Comprar", "2026-05-08", True), ("Montar", "2026-05-11", False)]  # fmt: skip
    core.planning.delete_project(p["id"])
    assert core.db.value("SELECT COUNT(*) FROM tasks") == 0 == core.db.value("SELECT COUNT(*) FROM task_deps")


def test_failed_project_leaves_nothing(core):
    with pytest.raises(PlanError):
        core.planning.create_project("X", "Y", [{"title": "a", "depends_on": [9]}])
    assert not core.planning.projects() and not core.planning.tasks()


def test_reminders_fire_once_and_repeat_keeps_local_hour(core):
    r = core.agenda.add_reminder("Agua", clock.iso(clock.now() + timedelta(hours=1)), "daily")
    past = clock.now() - timedelta(minutes=1)
    core.db.update("reminders", r["id"], {"due_at": clock.iso(past)})
    assert core.agenda.fire_due("UTC") == 1 and core.agenda.fire_due("UTC") == 0
    nxt = clock.parse(core.agenda.reminders()[0]["due_at"])
    assert nxt > clock.now() and nxt.minute == past.minute
    # cambio de horario en Madrid (29-mar-2026): sigue siendo a las 9 locales
    due = clock.parse(clock.local_to_utc("2099-03-28T09:00", "Europe/Madrid"))
    assert clock.human(clock.iso(clock.advance(due, "daily", "Europe/Madrid")), "UTC") == "2099-03-29 07:00"
    with pytest.raises(ValueError):
        core.agenda.add_reminder("tarde", "2020-01-01T00:00:00Z")


def test_ics_escapes(core):
    core.agenda.add_event("Cena, con; Ana", "2099-01-01T20:00:00.000000Z", None)
    assert "SUMMARY:Cena\\, con\\; Ana" in core.agenda.ics()


def _docx(text):
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(
            "word/document.xml", f'<w:document xmlns:w="{ns}"><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:document>'
        )
    return buf.getvalue()


def test_documents_are_read_or_reported_as_unread(core):
    k = core.knowledge
    d = k.add_file("nota.docx", "", _docx("El servomotor MG996R consume 2.5 A"), ["robot"])
    assert d["status"] == "procesado" and run(k.search("servomotores"))[0]["document_id"] == d["id"]
    assert k.add_file("copia.docx", "", _docx("El servomotor MG996R consume 2.5 A"), [])["duplicate"]
    for name, data in (("malo.pdf", b"%PDF-1.4 basura"), ("x.exe", b"MZ"), ("vacio.txt", b"  "), ("m.docx", b"PK")):
        bad = k.add_file(name, "", data, [])
        assert bad["status"] == "error" and bad["error"] and not bad["text"]
    n = k.add_note("Idea", "Usar rodamientos", ["robot"])
    k.link(d["id"], n["id"], "amplía")
    assert k.get(n["id"])["links"][0]["title"] == "nota.docx" and len(k.all(tag="robot")) == 2
    assert k.delete(d["id"]) and not run(k.search("servomotor"))


@pytest.mark.skipif(not shutil.which("tesseract"), reason="Tesseract no instalado")
def test_ocr(core):
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (900, 200), "white")
    ImageDraw.Draw(img).text((30, 60), "FACTURA 2048", fill="black", font=ImageFont.load_default(80))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    assert "2048" in core.knowledge.add_file("f.png", "", buf.getvalue(), [])["text"]


def test_workspace_is_a_cage(core, tmp_path):
    w = core.workspace
    assert w.write("notas/a.txt", "uno", overwrite=False)["verified"]
    (tmp_path / "secreto.txt").write_text("no")
    (w.root / "enlace").symlink_to(tmp_path)
    for bad in ("../booths.db", "/etc/passwd", "enlace/secreto.txt", ".papelera/x", "."):
        with pytest.raises(WorkspaceError):
            w.read(bad)
    with pytest.raises(WorkspaceError):
        w.write("notas/a.txt", "dos", overwrite=False)
    w.delete("notas/a.txt")
    assert not w.all() and len(list((w.root / ".papelera").iterdir())) == 1


def test_research_verifies_quotes(core, web):
    web["https://es.wikipedia.org/w/api.php?action=query&format=json&generator"] = {
        "query": {"pages": {"1": {"title": "Alan Turing", "index": 1, "extract": "Matemático británico."}}}
    }
    r = run(core.research.search("Turing"))
    assert r["results"][0]["url"] == "https://es.wikipedia.org/wiki/Alan_Turing" and len(r["failures"]) == 2
    web["https://museo.gob.mx/"] = "<title>Museo</title><p>Alan Turing nació en Londres el 23 de junio de 1912.</p>"
    rid = core.research.open("Turing", "¿Cuándo nació?")["id"]
    n = core.research.add_source(rid, run(core.research.read("https://museo.gob.mx/turing")))
    out = core.research.save_report(rid, summary="Nació en 1912.", contradictions=[], uncertainties=["Hora exacta"], claims=[
        {"text": "Nació en 1912", "type": "hecho", "sources": [n], "quote": "nació en LONDRES el 23 de junio de 1912"},
        {"text": "Nació en París", "type": "hecho", "sources": [n, 7], "quote": "nació en París en 1912"},
    ])  # fmt: skip
    assert out["verified"] == 1 and len(out["problems"]) == 2
    got = core.research.get(rid)
    assert [c["verified"] for c in got["report"]["claims"]] == [True, False]
    assert got["sources"][0]["credibility"]["level"] == "alta" and "consultado" in got["bibliography"][0]
    assert "_(sin verificar)_" in core.research.markdown(rid)
    core.research.save_report(rid, summary="v2", claims=[], contradictions=[], uncertainties=[])
    assert core.research.get(rid)["version"] == 2 and len(core.research.get(rid)["history"]) == 1


def test_no_access_to_private_network():
    for host in ("127.0.0.1", "10.0.0.5", "169.254.169.254", "::1", "192.168.1.1", "localhost"):
        with pytest.raises(FetchError):
            run(public_address(host))
    for url in ("file:///etc/passwd", "http://u:p@a.com", "http://a.com:8080/", "ftp://a.com"):
        with pytest.raises(FetchError):
            check_url(url)
