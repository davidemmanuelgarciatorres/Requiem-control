"""API HTTP. Todo exige una sesión emparejada, salvo el estado mínimo y el propio emparejamiento."""

import asyncio
import contextlib
import io
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import (
    APIRouter,
    Cookie,
    Depends,
    FastAPI,
    File,
    Form,
    Header,
    HTTPException,
    Request,
    Response,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from booths import __version__, clock
from booths.config import Config
from booths.core.app import SECRET_NAMES, Core
from booths.core.costs import BudgetExceeded
from booths.core.intent import Tier
from booths.core.live import talk
from booths.core.orchestrator import Conflict
from booths.core.providers import ProviderError
from booths.db import Row, dumps, new_id
from booths.engines.diagnostics import Diagnostics
from booths.engines.memory import Kind
from booths.engines.planning import PlanError, Status
from booths.engines.workspace import WorkspaceError
from booths.security import PairingError, audit
from booths.settings import UserSettings

MAX_UPLOAD = 25_000_000
MAX_BODY = MAX_UPLOAD + 100_000
COOKIE = "booths_session"
STATIC = Path(__file__).parent / "static"
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; connect-src 'self'; "
    "manifest-src 'self'; worker-src 'self'; font-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'"
)


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PairIn(Body):
    code: str = Field(max_length=20)
    name: str = Field(max_length=60)
    timezone: str | None = None
    web: bool = False


class ChatIn(Body):
    text: str = Field("", max_length=20_000)
    conversation_id: str | None = None
    images: list[str] = Field([], max_length=4)
    capabilities: list[str] = Field([], max_length=30)
    tier: Tier | None = None
    client_key: str | None = Field(None, max_length=64)
    voice: bool = False
    locked: bool = False


class DecisionIn(Body):
    approve: bool


class DeviceIn(Body):
    ok: bool
    detail: str = Field("", max_length=8000)


class MemoryIn(Body):
    kind: Kind = "dato"
    subject: str = Field(min_length=1, max_length=300)
    content: str = Field(min_length=1, max_length=2000)


class MemoryPatch(Body):
    subject: str | None = Field(None, min_length=1, max_length=300)
    content: str | None = Field(None, min_length=1, max_length=2000)
    status: Literal["activa", "archivada"] | None = None


class ProjectIn(Body):
    title: str = Field(min_length=1, max_length=300)
    goal: str = Field("", max_length=2000)


class ProjectPatch(Body):
    title: str | None = Field(None, min_length=1, max_length=300)
    goal: str | None = Field(None, max_length=2000)
    status: Literal["activo", "pausado", "terminado"] | None = None


class TaskIn(Body):
    title: str = Field(min_length=1, max_length=300)
    notes: str = Field("", max_length=2000)
    priority: Literal[1, 2, 3] = 2
    due: str | None = None
    estimate_hours: float | None = Field(None, gt=0, le=1000)
    project_id: str | None = None
    parent_id: str | None = None
    depends_on: list[str] = []


class TaskPatch(Body):
    title: str | None = Field(None, min_length=1, max_length=300)
    notes: str | None = Field(None, max_length=2000)
    priority: Literal[1, 2, 3] | None = None
    status: Status | None = None
    due: str | None = None
    force: bool = False


class NoteIn(Body):
    title: str = Field(min_length=1, max_length=300)
    text: str = Field(min_length=1, max_length=500_000)
    tags: list[str] = Field([], max_length=20)
    project_id: str | None = None


class NotePatch(Body):
    title: str | None = Field(None, min_length=1, max_length=300)
    text: str | None = Field(None, min_length=1, max_length=500_000)
    tags: list[str] | None = Field(None, max_length=20)
    project_id: str | None = None


class LinkIn(Body):
    other: str
    label: str = Field(min_length=1, max_length=100)


class EventIn(Body):
    title: str = Field(min_length=1, max_length=300)
    start: str
    end: str | None = None
    location: str = Field("", max_length=300)
    notes: str = Field("", max_length=2000)


class ReminderIn(Body):
    text: str = Field(min_length=1, max_length=300)
    at: str
    repeat: Literal["hourly", "daily", "weekdays", "weekly"] | None = None


class JobIn(Body):
    title: str = Field(min_length=1, max_length=300)
    prompt: str = Field(min_length=1, max_length=4000)
    at: str
    repeat: Literal["hourly", "daily", "weekdays", "weekly"] | None = None
    max_cost: float = Field(0.05, gt=0, le=1)


class SecretIn(Body):
    value: str = Field(min_length=8, max_length=500)


class ReadIn(Body):
    ids: list[int] = Field(max_length=200)


def core_of(request: Request) -> Core:
    core: Core = request.app.state.core
    return core


C = Annotated[Core, Depends(core_of)]


def session(
    core: C, request: Request, authorization: Annotated[str | None, Header()] = None,
    booths_session: Annotated[str | None, Cookie()] = None, x_booths: Annotated[str | None, Header()] = None,
) -> Row:  # fmt: skip
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:]
    elif booths_session:
        # Con cookie se exige una cabecera propia: otro sitio web no puede enviarla.
        if request.method not in ("GET", "HEAD") and x_booths != "1":
            raise HTTPException(403, "Solicitud no permitida.")
        token = booths_session
    else:
        raise HTTPException(401, "Empareja este dispositivo.")
    row = core.sessions.verify(token)
    if not row:
        raise HTTPException(401, "La sesión ya no es válida. Vuelve a emparejar.")
    return row


S = Annotated[Row, Depends(session)]
public = APIRouter(prefix="/api")
api = APIRouter(prefix="/api", dependencies=[Depends(session)])


def found(value: Any) -> Any:
    if not value:
        raise HTTPException(404, "No existe.")
    return value


def utc(core: Core, value: str) -> str:
    return clock.local_to_utc(value, core.settings.current.timezone)


# --- acceso ---
@public.get("/health")
def health() -> Row:
    return {"name": "BOOTHS", "version": __version__}


@public.post("/pair")
def pair(core: C, body: PairIn, response: Response) -> Row:
    first = not core.sessions.all()
    try:
        token, row = core.sessions.pair(body.code, body.name)
    except PairingError as e:
        raise HTTPException(403, str(e)) from e
    if first and body.timezone and clock.valid_zone(body.timezone):
        core.settings.update({"timezone": body.timezone})
    out: Row = {"id": row["id"], "name": row["name"]}
    if body.web:
        response.set_cookie(COOKIE, token, max_age=180 * 86_400, httponly=True, samesite="strict",
                            secure=core.config.secure_cookie)  # fmt: skip
    else:
        out["token"] = token
    return out


@api.get("/me")
def me(s: S) -> Row:
    return {"id": s["id"], "name": s["name"], "version": __version__}


@api.get("/sessions")
def sessions(core: C) -> list[Row]:
    return core.sessions.all()


@api.delete("/sessions/{id_}")
def revoke(core: C, s: S, id_: str, response: Response) -> Row:
    found(core.sessions.revoke(id_, s["name"]))
    if id_ == s["id"]:
        response.delete_cookie(COOKIE)
    return {"ok": True}


@api.post("/sessions/code")
def new_code(core: C, s: S) -> Row:
    audit(core.db, s["name"], "session.code_created")
    return {"code": core.sessions.new_code(), "minutes": 15}


# --- conversación y tareas ---
@api.post("/chat")
async def chat(core: C, s: S, body: ChatIn) -> Row:
    if not body.text and not body.images:
        raise HTTPException(422, "Escribe algo o adjunta una imagen.")
    for name in body.images:
        if Path(name).name != name or not (core.images / name).is_file():
            raise HTTPException(422, "La imagen adjunta ya no existe.")
    return await core.orchestrator.start(
        body.text, conversation_id=body.conversation_id, images=body.images, capabilities=set(body.capabilities),
        tier=body.tier, client_key=body.client_key, actor=s["name"], device=s["id"],
        voice=body.voice, locked=body.locked,
    )  # fmt: skip


@api.post("/voice")
async def voice(core: C, file: Annotated[UploadFile, File()]) -> Row:
    """Pasa a texto una orden hablada (WAV corto). El audio no se guarda."""
    data = await _bytes(file)
    if len(data) > 2_000_000 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise HTTPException(422, "El audio debe ser un WAV de menos de 2 MB.")
    try:
        return {"text": await core.transcribe(data)}
    except (ProviderError, BudgetExceeded) as e:
        raise HTTPException(503, str(e)) from e


class SpeechIn(Body):
    text: str = Field(min_length=1, max_length=4000)


@api.post("/speech")
async def speech(core: C, body: SpeechIn) -> Response:
    """Lee un texto con la voz de BOOTHS: PCM de 24 kHz, mono, 16 bits.

    Si no puede, el cliente usa su propia voz: 204 si el usuario lo prefiere así, 503 si algo falla.
    """
    if core.settings.current.voice == "telefono":
        return Response(status_code=204)
    audio = core.voice.speak(body.text)
    try:
        first = await anext(audio)
    except (ProviderError, BudgetExceeded) as e:
        raise HTTPException(503, str(e)) from e

    async def stream() -> AsyncIterator[bytes]:
        async with contextlib.aclosing(audio):
            yield first
            async for piece in audio:
                yield piece

    return StreamingResponse(stream(), media_type="audio/l16;rate=24000;channels=1")


@public.websocket("/live")
async def live(ws: WebSocket, locked: bool = False) -> None:
    """Plática en vivo. Solo con el token en la cabecera: la cookie no vale, porque otra web podría abrir el enlace."""
    core: Core = ws.app.state.core
    scheme, _, token = ws.headers.get("authorization", "").partition(" ")
    row = core.sessions.verify(token) if scheme == "Bearer" else None
    if not row:
        await ws.close(4401)
        return
    await ws.accept()

    async def receive() -> bytes | None:
        while True:
            m = await ws.receive()
            if m["type"] == "websocket.disconnect":
                return None
            if (data := m.get("bytes")) and len(data) <= 32_000:
                return bytes(data)

    async def send(message: bytes | Row) -> None:
        with contextlib.suppress(WebSocketDisconnect, RuntimeError):  # si ya colgó, lo dirá receive()
            await (ws.send_bytes(message) if isinstance(message, bytes) else ws.send_text(dumps(message)))

    await talk(core, receive, send, locked=locked, actor=row["name"])
    with contextlib.suppress(WebSocketDisconnect, RuntimeError):
        await ws.close()


@api.get("/runs/{id_}")
def run(core: C, id_: str) -> Row:
    return core.orchestrator.public(id_)


@api.get("/runs/{id_}/events")
async def run_events(core: C, id_: str) -> StreamingResponse:
    core.orchestrator.public(id_)

    async def stream() -> AsyncIterator[str]:
        async for event in core.orchestrator.events(id_):
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})


@api.post("/runs/{id_}/cancel")
async def cancel(core: C, s: S, id_: str) -> Row:
    return core.orchestrator.cancel(id_, s["name"])


@api.post("/actions/{id_}/decision")
async def decision(core: C, s: S, id_: str, body: DecisionIn) -> Row:
    return core.orchestrator.resolve(id_, body.approve, s["name"])


@api.post("/actions/{id_}/result")
async def device_result(core: C, s: S, id_: str, body: DeviceIn) -> Row:
    return core.orchestrator.device_result(id_, body.ok, body.detail, s["name"], s["id"])


@api.get("/missions")
def missions(core: C) -> Row:
    cols = "id, conversation_id, kind, title, status, provider, model, steps, cost, error, created_at, finished_at"
    pending = core.db.all("SELECT a.*, r.title AS run_title FROM actions a JOIN runs r ON r.id=a.run_id "
                          "WHERE a.status IN ('pendiente','dispositivo') ORDER BY a.created_at")  # fmt: skip
    return {
        "active": core.db.all(f"SELECT {cols} FROM runs WHERE status IN ('en_marcha','esperando') ORDER BY created_at"),
        "recent": core.db.all(
            f"SELECT {cols} FROM runs WHERE status NOT IN ('en_marcha','esperando') ORDER BY finished_at DESC LIMIT 30"
        ),
        "approvals": [{**core.orchestrator.action_view(a), "run_title": a["run_title"]} for a in pending],
        "jobs": core.db.all("SELECT * FROM jobs WHERE enabled=1 ORDER BY next_run"),
        "research": core.research.all()[:10],
        "errors": core.db.all("SELECT * FROM errors ORDER BY id DESC LIMIT 20"),
    }


@api.post("/jobs")
def add_job(core: C, s: S, body: JobIn) -> Row:
    audit(core.db, s["name"], "job.created", title=body.title)
    return core.create_job(body.title, body.prompt, utc(core, body.at), body.repeat, body.max_cost)


@api.delete("/jobs/{id_}")
def delete_job(core: C, s: S, id_: str) -> Row:
    found(core.db.run("DELETE FROM jobs WHERE id=?", id_))
    audit(core.db, s["name"], "job.deleted", job=id_)
    return {"ok": True}


@api.get("/conversations")
def conversations(core: C) -> list[Row]:
    return core.db.all("SELECT id, title, created_at, updated_at FROM conversations ORDER BY updated_at DESC LIMIT 200")


@api.get("/conversations/{id_}")
def conversation(core: C, id_: str) -> Row:
    c = found(core.db.one("SELECT id, title, created_at, updated_at FROM conversations WHERE id=?", id_))
    rows = core.db.all("SELECT * FROM messages WHERE conversation_id=? ORDER BY id DESC LIMIT 200", id_)
    active = core.db.value("SELECT id FROM runs WHERE conversation_id=? AND status IN ('en_marcha','esperando')", id_)
    return {**c, "messages": [{**m, "meta": json.loads(m["meta"])} for m in reversed(rows)], "active_run": active}


@api.delete("/conversations/{id_}")
async def delete_conversation(core: C, s: S, id_: str) -> Row:
    found(core.db.one("SELECT 1 FROM conversations WHERE id=?", id_))
    for r in core.db.all("SELECT id FROM runs WHERE conversation_id=? AND status IN ('en_marcha','esperando')", id_):
        core.orchestrator.cancel(r["id"], s["name"])
    names = [n for m in core.db.all("SELECT meta FROM messages WHERE conversation_id=?", id_)
             for n in json.loads(m["meta"]).get("images", [])]  # fmt: skip
    core.db.run("DELETE FROM conversations WHERE id=?", id_)
    for n in names:
        (core.images / Path(n).name).unlink(missing_ok=True)
    audit(core.db, s["name"], "conversation.deleted", conversation=id_)
    return {"ok": True}


# --- imágenes ---
def _store_image(data: bytes, folder: Path) -> str:
    """Endereza, quita metadatos (GPS incluido) y reduce: menos datos expuestos y menos tokens."""
    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.width * im.height > 60_000_000:
                raise HTTPException(422, "La imagen es demasiado grande.")
            img = ImageOps.exif_transpose(im)
            if img.mode in ("RGBA", "LA", "P"):
                rgba = img.convert("RGBA")
                flat = Image.new("RGB", rgba.size, "white")
                flat.paste(rgba, mask=rgba.getchannel("A"))
            else:
                flat = img.convert("RGB")
            flat.thumbnail((1568, 1568))
            name = f"{new_id()}.jpg"
            flat.save(folder / name, "JPEG", quality=85)
            return name
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise HTTPException(422, "No es una imagen que pueda abrir.") from e


async def _bytes(file: UploadFile) -> bytes:
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "El archivo supera los 25 MB.")
    if not data:
        raise HTTPException(422, "El archivo está vacío.")
    return data


@api.post("/images")
async def upload_image(core: C, file: Annotated[UploadFile, File()]) -> Row:
    return {"image": await asyncio.to_thread(_store_image, await _bytes(file), core.images)}


@api.get("/images/{name}")
def image(core: C, name: str) -> FileResponse:
    path = core.images / Path(name).name
    found(path.is_file())
    return FileResponse(path, media_type="image/jpeg")


# --- memoria ---
@api.get("/memories")
async def memories(core: C, q: str = "") -> list[Row]:
    return await core.memory.search(q, 20) if q.strip() else core.memory.all()


@api.post("/memories")
def add_memory(core: C, body: MemoryIn) -> Row:
    return core.memory.save(kind=body.kind, subject=body.subject, content=body.content, approved=True, source="manual")


@api.patch("/memories/{id_}")
def patch_memory(core: C, id_: str, body: MemoryPatch) -> Row:
    return core.memory.update(id_, **body.model_dump())


@api.delete("/memories/{id_}")
def delete_memory(core: C, s: S, id_: str) -> Row:
    found(core.memory.delete(id_))
    audit(core.db, s["name"], "memory.deleted", memory=id_)
    return {"ok": True}


# --- proyectos ---
@api.get("/projects")
def projects(core: C) -> list[Row]:
    return core.planning.projects()


@api.post("/projects")
def add_project(core: C, body: ProjectIn) -> Row:
    return core.planning.create_project(body.title, body.goal)


@api.get("/projects/{id_}")
def project(core: C, id_: str) -> Row:
    return {**core.planning.project(id_), "report": core.planning.report(id_)}


@api.patch("/projects/{id_}")
def patch_project(core: C, id_: str, body: ProjectPatch) -> Row:
    return core.planning.update_project(id_, **body.model_dump())


@api.delete("/projects/{id_}")
def delete_project(core: C, s: S, id_: str) -> Row:
    found(core.planning.delete_project(id_))
    audit(core.db, s["name"], "project.deleted", project=id_)
    return {"ok": True}


@api.get("/tasks")
def tasks(core: C) -> list[Row]:
    return core.planning.tasks(only_open=True)


@api.post("/tasks")
def add_task(core: C, body: TaskIn) -> Row:
    return core.planning.create_task(**{**body.model_dump(), "due": utc(core, body.due) if body.due else None})


@api.patch("/tasks/{id_}")
def patch_task(core: C, id_: str, body: TaskPatch) -> Row:
    data = body.model_dump()
    if body.due:
        data["due"] = utc(core, body.due)
    return core.planning.update_task(id_, **data)


@api.delete("/tasks/{id_}")
def delete_task(core: C, id_: str) -> Row:
    found(core.planning.delete_task(id_))
    return {"ok": True}


# --- conocimiento ---
@api.get("/documents")
async def documents(core: C, q: str = "", tag: str | None = None, project_id: str | None = None) -> list[Row]:
    return await core.knowledge.search(q, 12) if q.strip() else core.knowledge.all(tag, project_id)


@api.post("/documents")
async def upload_document(
    core: C, file: Annotated[UploadFile, File()], tags: Annotated[str, Form()] = "",
    project_id: Annotated[str | None, Form()] = None,
) -> Row:  # fmt: skip
    data = await _bytes(file)
    if project_id:
        core.planning.project(project_id)
    clean = [t.strip()[:40] for t in tags.split(",") if t.strip()][:20]
    return await asyncio.to_thread(
        core.knowledge.add_file, file.filename or "archivo", file.content_type or "", data, clean, project_id or None
    )


@api.post("/notes")
def add_note(core: C, body: NoteIn) -> Row:
    if body.project_id:
        core.planning.project(body.project_id)
    return core.knowledge.add_note(body.title, body.text, body.tags, body.project_id)


@api.get("/documents/{id_}")
def document(core: C, id_: str) -> Row:
    doc: Row = found(core.knowledge.get(id_))
    return doc


@api.patch("/documents/{id_}")
def patch_document(core: C, id_: str, body: NotePatch) -> Row:
    return core.knowledge.update(id_, **body.model_dump())


@api.post("/documents/{id_}/links")
def link_document(core: C, id_: str, body: LinkIn) -> Row:
    core.knowledge.link(id_, body.other, body.label)
    doc: Row = found(core.knowledge.get(id_))
    return doc


@api.delete("/documents/{id_}")
def delete_document(core: C, s: S, id_: str) -> Row:
    found(core.knowledge.delete(id_))
    audit(core.db, s["name"], "document.deleted", document=id_)
    return {"ok": True}


@api.get("/research/{id_}")
def research(core: C, id_: str) -> Row:
    r: Row = found(core.research.get(id_))
    return r


@api.get("/research/{id_}/markdown")
def research_markdown(core: C, id_: str) -> PlainTextResponse:
    return PlainTextResponse(found(core.research.markdown(id_)), media_type="text/markdown")


@api.delete("/research/{id_}")
def delete_research(core: C, s: S, id_: str) -> Row:
    found(core.research.delete(id_))
    audit(core.db, s["name"], "research.deleted", research=id_)
    return {"ok": True}


# --- agenda ---
@api.get("/agenda")
def agenda(core: C) -> Row:
    now = clock.now()
    return {
        "events": core.agenda.events(clock.iso(now), clock.iso(now.replace(year=now.year + 1, day=min(now.day, 28)))),
        "reminders": core.agenda.reminders(),
    }


@api.post("/events")
def add_event(core: C, body: EventIn) -> Row:
    return core.agenda.add_event(body.title, utc(core, body.start), utc(core, body.end) if body.end else None,
                                 body.location, body.notes)  # fmt: skip


@api.delete("/events/{id_}")
def delete_event(core: C, id_: str) -> Row:
    found(core.agenda.delete_event(id_))
    return {"ok": True}


@api.get("/agenda.ics")
def ics(core: C) -> PlainTextResponse:
    return PlainTextResponse(core.agenda.ics(), media_type="text/calendar",
                             headers={"Content-Disposition": 'attachment; filename="booths.ics"'})  # fmt: skip


@api.post("/reminders")
def add_reminder(core: C, body: ReminderIn) -> Row:
    return core.agenda.add_reminder(body.text, utc(core, body.at), body.repeat)


@api.delete("/reminders/{id_}")
def cancel_reminder(core: C, id_: str) -> Row:
    found(core.agenda.cancel_reminder(id_))
    return {"ok": True}


@api.get("/notifications")
def notifications(core: C, after: int = 0, unread: bool = True) -> list[Row]:
    return core.agenda.notifications(unread, after)


@api.post("/notifications/read")
def read_notifications(core: C, body: ReadIn) -> Row:
    core.agenda.mark_read(body.ids)
    return {"ok": True}


# --- archivos de trabajo ---
@api.get("/files")
def files(core: C) -> list[Row]:
    return core.workspace.all()


@api.get("/files/{path:path}")
def file(core: C, path: str) -> PlainTextResponse:
    return PlainTextResponse(core.workspace.read(path))


# --- sistema ---
@api.get("/costs")
def costs(core: C) -> Row:
    return core.costs.summary()


@api.get("/status")
def status(core: C) -> Row:
    """Indicador ligero para la cabecera; no hace comprobaciones de red."""
    provider = core.configured()
    return {
        "provider": provider, "limited": provider == "limitado",
        "active": core.db.value("SELECT COUNT(*) FROM runs WHERE status='en_marcha'"),
        "approvals": core.db.value("SELECT COUNT(*) FROM actions WHERE status='pendiente'"),
        "last_notification": core.db.value("SELECT COALESCE(MAX(id), 0) FROM notifications"),
        "unread": core.db.value("SELECT COUNT(*) FROM notifications WHERE read_at IS NULL"),
        "spent_today": core.costs.spent("day"), "daily_budget": core.settings.current.daily_budget,
        "pending_memories": core.db.value("SELECT COUNT(*) FROM memories WHERE status='pendiente'"),
    }  # fmt: skip


@api.post("/diagnostics")
async def diagnostics(request: Request) -> list[Row]:
    diag: Diagnostics = request.app.state.diagnostics
    return await diag.run()


@api.get("/audit")
def audit_log(core: C, limit: int = 100) -> list[Row]:
    return core.db.all("SELECT * FROM audit ORDER BY id DESC LIMIT ?", min(max(limit, 1), 500))


@api.get("/tools")
def tools(core: C) -> list[Row]:
    return [{"name": t.name, "description": t.description, "risk": t.risk, "runs_on": t.runs_on,
             "category": t.category} for t in core.tools.all()]  # fmt: skip


@api.get("/settings")
def get_settings(core: C) -> Row:
    return {**core.settings.current.model_dump(), "secrets": core.vault.names()}


@api.patch("/settings")
def patch_settings(core: C, s: S, body: dict[str, Any]) -> Row:
    unknown = set(body) - set(UserSettings.model_fields)
    if unknown:
        raise HTTPException(422, f"Ajuste desconocido: {', '.join(sorted(unknown))}")
    allowed = {t.name for t in core.tools.all() if t.risk == "sensible"}
    if bad := set(body.get("trusted_tools") or []) - allowed:
        raise HTTPException(422, f"No se puede dar confianza permanente a: {', '.join(sorted(bad))}")
    core.settings.update(body)
    audit(core.db, s["name"], "settings.changed", keys=sorted(body))
    return get_settings(core)


@api.put("/secrets/{name}")
def set_secret(core: C, s: S, name: str, body: SecretIn) -> Row:
    found(name in SECRET_NAMES)
    core.vault.set(name, body.value)
    if name == "gemini_api_key":
        core.rests.clear()  # clave nueva, cuota nueva
    if name == "tavily_api_key":
        core.research.wake()
    order = core.settings.current.provider_order
    if name == "gemini_api_key" and "gemini" not in order:  # instalaciones anteriores a Gemini
        core.settings.update({"provider_order": ["gemini", *order]})
    audit(core.db, s["name"], "secret.saved", name=name)
    return {"ok": True}


@api.delete("/secrets/{name}")
def delete_secret(core: C, s: S, name: str) -> Row:
    found(core.vault.delete(name))
    audit(core.db, s["name"], "secret.deleted", name=name)
    return {"ok": True}


@api.post("/backup")
async def backup(core: C, s: S) -> Row:
    path = await asyncio.to_thread(core.backup)
    audit(core.db, s["name"], "backup.created", file=path.name)
    return {"file": path.name, "bytes": path.stat().st_size}


EXPORT = ("conversations", "messages", "memories", "projects", "tasks", "task_deps", "documents", "doc_links",
          "research", "sources", "events", "reminders", "jobs", "usage", "audit")  # fmt: skip


@api.get("/export")
def export(core: C, s: S) -> Response:
    """Todos los datos del usuario en JSON. Las credenciales nunca se incluyen."""
    audit(core.db, s["name"], "data.exported")
    data = {t: core.db.all(f"SELECT * FROM {t}") for t in EXPORT}
    body = json.dumps({"booths": __version__, "exported_at": clock.iso(), **data}, ensure_ascii=False)
    return Response(body, media_type="application/json",
                    headers={"Content-Disposition": 'attachment; filename="booths-export.json"'})  # fmt: skip


def create_app(config: Config | None = None, core: Core | None = None) -> FastAPI:
    core = core or Core(config or Config())

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await core.start()
        yield
        await core.stop()

    app = FastAPI(title="BOOTHS", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None,
                  openapi_url=None)  # fmt: skip
    app.state.core = core
    app.state.diagnostics = Diagnostics(core)

    @app.middleware("http")
    async def guard(request: Request, call_next: Any) -> Response:
        length = request.headers.get("content-length")
        if length and (not length.isdigit() or int(length) > MAX_BODY):
            return JSONResponse({"detail": "Demasiado grande."}, 413)
        # HttpURLConnection (cliente Java de escritorio) no sabe enviar PATCH.
        if request.method == "POST" and request.headers.get("x-http-method-override") == "PATCH":
            request.scope["method"] = "PATCH"
        response: Response = await call_next(request)
        response.headers.update({
            "Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
            "Permissions-Policy": "microphone=(self), camera=(self), geolocation=()",
        })  # fmt: skip
        response.headers.setdefault("Cache-Control", "no-store" if request.url.path.startswith("/api") else "no-cache")
        return response

    def error(code: int) -> Any:
        async def handler(_: Request, e: Exception) -> JSONResponse:
            return JSONResponse({"detail": "No existe." if isinstance(e, KeyError) else str(e)}, code)

        return handler

    async def invalid(_: Request, e: Exception) -> JSONResponse:
        assert isinstance(e, RequestValidationError | ValidationError)
        text = "; ".join(f"{x['loc'][-1] if x['loc'] else 'dato'}: {x['msg']}" for x in e.errors())
        return JSONResponse({"detail": text}, 422)

    app.add_exception_handler(KeyError, error(404))
    app.add_exception_handler(Conflict, error(409))
    app.add_exception_handler(PlanError, error(409))
    app.add_exception_handler(WorkspaceError, error(404))
    app.add_exception_handler(RequestValidationError, invalid)
    app.add_exception_handler(ValidationError, invalid)
    app.add_exception_handler(ValueError, error(422))
    app.include_router(public)
    app.include_router(api)
    app.mount("/", StaticFiles(directory=STATIC, html=True), name="web")
    return app
