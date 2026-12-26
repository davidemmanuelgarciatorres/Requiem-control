"""Herramientas reales que BOOTHS puede usar. El esquema de entrada sale del modelo Pydantic de cada una."""

from datetime import date, timedelta
from typing import Annotated, Any, Literal

from pydantic import Field

from booths import clock
from booths.core.intent import asks_to_remember
from booths.db import Row
from booths.engines.calc import CalcError, calculate
from booths.engines.memory import Kind
from booths.engines.planning import PlanError, Status
from booths.engines.weather import WeatherError, home
from booths.engines.workspace import WorkspaceError
from booths.net import FetchError
from booths.tools.registry import Args, Registry, Risk, Tool, ToolContext, ToolError

Id = Annotated[str, Field(min_length=1, max_length=40)]
Short = Annotated[str, Field(min_length=1, max_length=300)]
Long = Annotated[str, Field(max_length=100_000)]
LocalTime = Annotated[str, Field(description="Hora local del usuario, AAAA-MM-DDTHH:MM")]
Repeat = Literal["hourly", "daily", "weekdays", "weekly"]


def _utc(ctx: ToolContext, value: str) -> str:
    try:
        return clock.local_to_utc(value, ctx.core.settings.current.timezone)
    except ValueError as e:
        raise ToolError(str(e)) from e


def _local(ctx: ToolContext, value: str | None) -> str | None:
    return clock.human(value, ctx.core.settings.current.timezone) if value else None


# --- utilidades ---
class CalcArgs(Args):
    expression: str = Field(description="Ej.: (3+4)*2^3, sqrt(2)*pi, log(1000). Ángulos en radianes.")


async def calc(ctx: ToolContext, a: CalcArgs) -> Any:
    try:
        return {"expression": a.expression, "result": calculate(a.expression)}
    except CalcError as e:
        raise ToolError(str(e)) from e


class WeatherArgs(Args):
    place: str = Field("", max_length=80, description="Ciudad, y su estado o país si puede confundirse. Vacío: donde vive "
                       "el usuario")  # fmt: skip
    day: date | None = Field(
        None, description="AAAA-MM-DD, hasta 6 días después de hoy. Sin él: ahora y los próximos días"
    )


async def weather(ctx: ToolContext, a: WeatherArgs) -> Any:
    s = ctx.core.settings.current
    place = a.place or ("" if ctx.locked else home(s.profile))
    if not place:
        raise ToolError("Falta la ciudad. Pregunta cuál; si el usuario quiere que la recuerdes, va en su perfil.")
    try:
        return await ctx.core.weather.forecast(place, s.timezone, a.day)
    except WeatherError as e:
        raise ToolError(str(e)) from e


# --- memoria ---
class MemorySaveArgs(Args):
    kind: Kind
    subject: Short = Field(description="Tema corto y estable, p. ej. «café» o «horario de trabajo»")
    content: str = Field(min_length=1, max_length=2000, description="El dato, en una o dos frases")


async def memory_save(ctx: ToolContext, a: MemorySaveArgs) -> Any:
    approved = asks_to_remember(ctx.user_text)
    m = ctx.core.memory.save(
        kind=a.kind, subject=a.subject, content=a.content, approved=approved, source="conversación"
    )
    clash = [c for i in m["conflicts"] if (c := ctx.core.memory.get(i))]
    return {
        "id": m["id"], "status": m["status"],
        "note": "Guardado." if m["status"] == "activa" else
        "Queda PENDIENTE: el usuario no pidió guardarlo; puede aprobarlo en Memoria.",
        "possible_contradictions": [{"id": c["id"], "subject": c["subject"], "content": c["content"]} for c in clash],
    }  # fmt: skip


class QueryArgs(Args):
    query: Short


async def memory_search(ctx: ToolContext, a: QueryArgs) -> Any:
    found = await ctx.core.memory.search(a.query, 8)
    return [{k: m[k] for k in ("id", "kind", "subject", "content", "updated_at")} for m in found]


class MemoryUpdateArgs(Args):
    id: Id
    content: str = Field(min_length=1, max_length=2000)


async def memory_update(ctx: ToolContext, a: MemoryUpdateArgs) -> Any:
    try:
        m = ctx.core.memory.update(a.id, content=a.content)
    except KeyError as e:
        raise ToolError("No existe ese recuerdo.") from e
    return {"id": m["id"], "content": m["content"], "updated": True}


class ChatSearchArgs(Args):
    query: str = Field("", max_length=200, description="Palabras del tema. Vacío: las últimas conversaciones")


async def chat_search(ctx: ToolContext, a: ChatSearchArgs) -> Any:
    past, here = ctx.core.past, ctx.conversation_id
    return past.search(a.query, besides=here, limit=6, sure=False) if a.query else past.recent(here, 6)


class SuggestArgs(Args):
    on: bool


async def memory_suggestions(ctx: ToolContext, a: SuggestArgs) -> Any:
    ctx.core.settings.update({"learn": a.on})
    return {"proposes_memories": a.on}


class IdArgs(Args):
    id: Id


async def memory_delete(ctx: ToolContext, a: IdArgs) -> Any:
    if not ctx.core.memory.delete(a.id):
        raise ToolError("No existe ese recuerdo.")
    return {"deleted": True}


# --- agenda ---
class EventArgs(Args):
    title: Short
    start: LocalTime
    end: LocalTime | None = Field(None, description="Si falta, dura una hora")
    location: str = Field("", max_length=300)
    notes: str = Field("", max_length=2000)


async def calendar_add(ctx: ToolContext, a: EventArgs) -> Any:
    try:
        e = ctx.core.agenda.add_event(
            a.title, _utc(ctx, a.start), _utc(ctx, a.end) if a.end else None, a.location, a.notes
        )
    except ValueError as err:
        raise ToolError(str(err)) from err
    return {**e, "starts_at": _local(ctx, e["starts_at"]), "ends_at": _local(ctx, e["ends_at"])}


class RangeArgs(Args):
    start: LocalTime
    end: LocalTime


async def calendar_list(ctx: ToolContext, a: RangeArgs) -> Any:
    events = ctx.core.agenda.events(_utc(ctx, a.start), _utc(ctx, a.end))
    return [{**e, "starts_at": _local(ctx, e["starts_at"]), "ends_at": _local(ctx, e["ends_at"])} for e in events]


async def calendar_delete(ctx: ToolContext, a: IdArgs) -> Any:
    if not ctx.core.agenda.delete_event(a.id):
        raise ToolError("No existe ese evento.")
    return {"deleted": True}


class ReminderArgs(Args):
    text: Short
    at: LocalTime
    repeat: Repeat | None = None


async def reminder_add(ctx: ToolContext, a: ReminderArgs) -> Any:
    try:
        r = ctx.core.agenda.add_reminder(a.text, _utc(ctx, a.at), a.repeat)
    except ValueError as e:
        raise ToolError(str(e)) from e
    return {**r, "due_at": _local(ctx, r["due_at"])}


class NoArgs(Args):
    pass


async def reminder_list(ctx: ToolContext, a: NoArgs) -> Any:
    return [{**r, "due_at": _local(ctx, r["due_at"])} for r in ctx.core.agenda.reminders()]


async def reminder_cancel(ctx: ToolContext, a: IdArgs) -> Any:
    if not ctx.core.agenda.cancel_reminder(a.id):
        raise ToolError("No existe ese recordatorio o ya no está activo.")
    return {"cancelled": True}


# --- proyectos ---
class TaskSpec(Args):
    title: Short
    notes: str = Field("", max_length=2000)
    priority: Literal[1, 2, 3] = Field(2, description="1 alta, 2 normal, 3 baja")
    due: LocalTime | None = None
    estimate_hours: float | None = Field(None, gt=0, le=1000)
    parent: int | None = Field(None, description="Posición (1, 2…) de la tarea madre, que debe ir antes")
    depends_on: list[int] = Field([], description="Posiciones de tareas que deben terminar antes")


class ProjectArgs(Args):
    title: Short
    goal: str = Field(min_length=1, max_length=2000)
    tasks: list[TaskSpec] = Field([], max_length=60)


async def project_create(ctx: ToolContext, a: ProjectArgs) -> Any:
    specs = [{**t.model_dump(), "due": _utc(ctx, t.due) if t.due else None} for t in a.tasks]
    try:
        p = ctx.core.planning.create_project(a.title, a.goal, specs)
    except PlanError as e:
        raise ToolError(str(e)) from e
    return {"id": p["id"], "title": p["title"], "tasks": [_task(ctx, t) for t in p["tasks"]]}


def _task(ctx: ToolContext, t: Row) -> Row:
    keep = ("id", "title", "status", "priority", "project_id", "parent_id", "waiting_for", "overdue", "estimate_hours")
    return {
        **{k: t[k] for k in keep if t[k] not in (None, [], False)},
        **({"due": _local(ctx, t["due"])} if t["due"] else {}),
    }


async def project_list(ctx: ToolContext, a: NoArgs) -> Any:
    return [{k: p[k] for k in ("id", "title", "goal", "status", "progress", "done", "total")}
            for p in ctx.core.planning.projects()]  # fmt: skip


async def project_report(ctx: ToolContext, a: IdArgs) -> Any:
    try:
        return ctx.core.planning.report(a.id)
    except PlanError as e:
        raise ToolError(str(e)) from e


class ScheduleArgs(Args):
    id: Id = Field(description="Id del proyecto")
    start: LocalTime
    hours_per_day: float = Field(2, ge=0.5, le=24)


async def project_schedule(ctx: ToolContext, a: ScheduleArgs) -> Any:
    try:
        ctx.core.planning.project(a.id)
        return ctx.core.planning.schedule(a.id, _utc(ctx, a.start), a.hours_per_day, ctx.core.settings.current.timezone)
    except PlanError as e:
        raise ToolError(str(e)) from e


class ProjectStatusArgs(Args):
    id: Id
    status: Literal["activo", "pausado", "terminado"]


async def project_status(ctx: ToolContext, a: ProjectStatusArgs) -> Any:
    try:
        p = ctx.core.planning.update_project(a.id, status=a.status)
    except PlanError as e:
        raise ToolError(str(e)) from e
    return {"id": p["id"], "status": p["status"]}


async def project_delete(ctx: ToolContext, a: IdArgs) -> Any:
    if not ctx.core.planning.delete_project(a.id):
        raise ToolError("No existe ese proyecto.")
    return {"deleted": True}


class TaskArgs(Args):
    title: Short
    notes: str = Field("", max_length=2000)
    priority: Literal[1, 2, 3] = Field(2, description="1 alta, 2 normal, 3 baja")
    due: LocalTime | None = None
    estimate_hours: float | None = Field(None, gt=0, le=1000)
    project_id: Id | None = None
    parent_id: Id | None = None
    depends_on: list[Id] = Field([], max_length=20)


async def task_create(ctx: ToolContext, a: TaskArgs) -> Any:
    data = {**a.model_dump(), "due": _utc(ctx, a.due) if a.due else None}
    try:
        return _task(ctx, ctx.core.planning.create_task(**data))
    except PlanError as e:
        raise ToolError(str(e)) from e


class TaskUpdateArgs(Args):
    id: Id
    status: Status | None = None
    title: Short | None = None
    notes: str | None = Field(None, max_length=2000)
    priority: Literal[1, 2, 3] | None = None
    due: LocalTime | None = None


async def task_update(ctx: ToolContext, a: TaskUpdateArgs) -> Any:
    changes = a.model_dump(exclude={"id"}, exclude_none=True)
    if a.due:
        changes["due"] = _utc(ctx, a.due)
    try:
        return _task(ctx, ctx.core.planning.update_task(a.id, **changes))
    except PlanError as e:
        raise ToolError(str(e)) from e


class TaskListArgs(Args):
    project_id: Id | None = None
    only_next: bool = Field(False, description="Solo lo que se puede empezar ya")


async def task_list(ctx: ToolContext, a: TaskListArgs) -> Any:
    p = ctx.core.planning
    rows = p.next_actions(a.project_id) if a.only_next else p.tasks(a.project_id, only_open=True)
    return [_task(ctx, t) for t in rows[:80]]


async def task_delete(ctx: ToolContext, a: IdArgs) -> Any:
    if not ctx.core.planning.delete_task(a.id):
        raise ToolError("No existe esa tarea.")
    return {"deleted": True}


# --- conocimiento ---
async def knowledge_search(ctx: ToolContext, a: QueryArgs) -> Any:
    return await ctx.core.knowledge.search(a.query, 5)


class DocumentReadArgs(Args):
    id: Id
    offset: int = Field(0, ge=0, description="Carácter desde el que seguir leyendo")


async def document_read(ctx: ToolContext, a: DocumentReadArgs) -> Any:
    d = ctx.core.knowledge.get(a.id)
    if not d:
        raise ToolError("No existe ese documento.")
    if d["status"] != "procesado":
        raise ToolError(f"Ese documento no se pudo leer: {d['error']}")
    part = d["text"][a.offset : a.offset + 7000]
    end = a.offset + len(part)
    return {"title": d["title"], "text": part, "read_until": end, "total": d["chars"], "complete": end >= d["chars"]}


async def document_list(ctx: ToolContext, a: NoArgs) -> Any:
    return [{k: d[k] for k in ("id", "title", "kind", "status", "tags", "chars")}
            for d in ctx.core.knowledge.all()[:100]]  # fmt: skip


class NoteArgs(Args):
    title: Short
    text: Long
    tags: list[Annotated[str, Field(max_length=40)]] = Field([], max_length=10)
    project_id: Id | None = None


async def note_create(ctx: ToolContext, a: NoteArgs) -> Any:
    if a.project_id:
        try:
            ctx.core.planning.project(a.project_id)
        except PlanError as e:
            raise ToolError(str(e)) from e
    d = ctx.core.knowledge.add_note(a.title, a.text, a.tags, a.project_id)
    return {"id": d["id"], "title": d["title"], "chars": d["chars"]}


class LinkArgs(Args):
    a: Id
    b: Id
    label: Short = Field(description="Relación, p. ej. «amplía» o «contradice»")


async def document_link(ctx: ToolContext, a: LinkArgs) -> Any:
    try:
        ctx.core.knowledge.link(a.a, a.b, a.label)
    except KeyError as e:
        raise ToolError("Alguno de los documentos no existe.") from e
    except ValueError as e:
        raise ToolError(str(e)) from e
    return {"linked": True}


async def document_delete(ctx: ToolContext, a: IdArgs) -> Any:
    if not ctx.core.knowledge.delete(a.id):
        raise ToolError("No existe ese documento.")
    return {"deleted": True}


# --- investigación ---
class ResearchSearchArgs(Args):
    query: Short = Field(description="Términos de búsqueda, no una frase larga")
    scope: Literal["general", "academico", "enciclopedia"] = "general"


async def research_search(ctx: ToolContext, a: ResearchSearchArgs) -> Any:
    try:
        out = await ctx.core.research.search(a.query, a.scope)
    except FetchError as e:
        raise ToolError(str(e)) from e
    ctx.allowed_urls.update(r["url"] for r in out["results"])
    return out


class ResearchOpenArgs(Args):
    title: Short
    question: str = Field(min_length=1, max_length=1000)


async def research_open(ctx: ToolContext, a: ResearchOpenArgs) -> Any:
    return {"research_id": ctx.core.research.open(a.title, a.question)["id"]}


class WebReadArgs(Args):
    url: str = Field(max_length=2000)
    research_id: Id | None = Field(None, description="Si se indica, guarda la página como fuente numerada")
    offset: int = Field(0, ge=0)


async def web_read(ctx: ToolContext, a: WebReadArgs) -> Any:
    try:
        page = await ctx.core.research.read(a.url)
        n = ctx.core.research.add_source(a.research_id, page) if a.research_id else None
    except FetchError as e:
        raise ToolError(str(e)) from e
    except KeyError as e:
        raise ToolError("No existe ese expediente de investigación.") from e
    part = page["text"][a.offset : a.offset + 7000]
    end = a.offset + len(part)
    return {
        "source_number": n, "url": page["url"], "title": page["title"], "text": part, "read_until": end,
        "total": len(page["text"]), "complete": end >= len(page["text"]),
    }  # fmt: skip


class Claim(Args):
    text: str = Field(min_length=1, max_length=1000)
    type: Literal["hecho", "inferencia", "hipotesis"]
    sources: list[int] = Field([], description="Números de fuente leídos con web_read")
    quote: str | None = Field(None, max_length=600, description="Obligatoria en hechos: cita LITERAL de la fuente")


class ReportArgs(Args):
    research_id: Id
    summary: str = Field(min_length=1, max_length=8000)
    claims: list[Claim] = Field(min_length=1, max_length=40)
    contradictions: list[str] = Field([], max_length=20)
    uncertainties: list[str] = Field([], max_length=20)


async def research_report(ctx: ToolContext, a: ReportArgs) -> Any:
    try:
        return ctx.core.research.save_report(
            a.research_id, summary=a.summary, claims=[c.model_dump() for c in a.claims],
            contradictions=a.contradictions, uncertainties=a.uncertainties,
        )  # fmt: skip
    except KeyError as e:
        raise ToolError("No existe ese expediente de investigación.") from e


# --- archivos ---
class PathArgs(Args):
    path: Short


async def file_list(ctx: ToolContext, a: NoArgs) -> Any:
    return ctx.core.workspace.all()


async def file_read(ctx: ToolContext, a: PathArgs) -> Any:
    try:
        text = ctx.core.workspace.read(a.path)
    except WorkspaceError as e:
        raise ToolError(str(e)) from e
    return {"path": a.path, "text": text[:7000], "complete": len(text) <= 7000}


class FileWriteArgs(Args):
    path: Short
    text: Long
    overwrite: bool = False


async def file_write(ctx: ToolContext, a: FileWriteArgs) -> Any:
    try:
        return ctx.core.workspace.write(a.path, a.text, overwrite=a.overwrite)
    except (WorkspaceError, OSError) as e:
        raise ToolError(str(e)) from e


async def file_delete(ctx: ToolContext, a: PathArgs) -> Any:
    try:
        return {"moved_to_trash": ctx.core.workspace.delete(a.path)}
    except WorkspaceError as e:
        raise ToolError(str(e)) from e


# --- trabajos programados ---
class JobArgs(Args):
    title: Short
    prompt: str = Field(min_length=1, max_length=4000, description="Lo que BOOTHS hará por su cuenta")
    at: LocalTime
    repeat: Repeat | None = None
    max_cost: float = Field(0.05, gt=0, le=1, description="Gasto máximo por ejecución en dólares")


async def job_schedule(ctx: ToolContext, a: JobArgs) -> Any:
    try:
        j = ctx.core.create_job(a.title, a.prompt, _utc(ctx, a.at), a.repeat, a.max_cost)
    except ValueError as e:
        raise ToolError(str(e)) from e
    return {"id": j["id"], "title": j["title"], "next_run": _local(ctx, j["next_run"]), "repeat": j["repeat"]}


async def briefing(ctx: ToolContext, a: NoArgs) -> Any:
    """Lo de hoy: agenda, recordatorios, tareas que tocan y lo que espera una respuesta."""
    core, now = ctx.core, clock.now()
    return {
        "events": await calendar_list(ctx, RangeArgs(start=clock.iso(now), end=clock.iso(now + timedelta(hours=24)))),
        "reminders": (await reminder_list(ctx, NoArgs()))[:10],
        "next_tasks": [_task(ctx, t) for t in core.planning.next_actions(limit=6)],
        "pending_approvals": core.db.value("SELECT COUNT(*) FROM actions WHERE status='pendiente'"),
    }


# --- las ejecuta el dispositivo conectado ---
class AlarmArgs(Args):
    hour: int = Field(ge=0, le=23)
    minute: int = Field(ge=0, le=59)
    label: str = Field("", max_length=100)


class TimerArgs(Args):
    seconds: int = Field(ge=1, le=86_400)
    label: str = Field("", max_length=100)


class DeviceEventArgs(EventArgs):
    pass


class MapArgs(Args):
    query: Short = Field(description="Lugar o dirección")
    navigate: bool = Field(False, description="true: iniciar la ruta hacia allí")


class OpenUrlArgs(Args):
    url: str = Field(pattern=r"^https?://", max_length=2000)


class AppArgs(Args):
    name: Short = Field(description="Nombre visible de la app instalada")


class PlayArgs(Args):
    query: str = Field("", max_length=200, description="Canción, artista o lista. Vacío: seguir con lo que hubiera")
    app: str = Field("", max_length=60, description="App de música. Vacío: la última que usó")
    may_open: bool = Field(False, description="True solo si el usuario acepta que se abra la app en pantalla")


class MediaControlArgs(Args):
    action: Literal["play", "pause", "next", "previous", "louder", "quieter", "what"]


class ScreenArgs(Args):
    action: Literal["open", "read", "tap", "type", "scroll_down", "scroll_up", "back", "home"]
    app: str = Field("", max_length=60, description="Con open: nombre de la app")
    ref: int | None = Field(None, ge=1, le=500, description="Con tap o type: número del elemento en la última lectura")
    text: str = Field("", max_length=500, description="Con type: qué escribir. Con open: qué buscar dentro de la app")
    submit: bool = Field(False, description="Con type: pulsar Intro después")


class SensitiveTapArgs(Args):
    ref: int = Field(ge=1, le=500, description="Número del elemento en la última lectura")
    label: Short = Field(description="Texto exacto del botón, tal como se leyó")
    purpose: Short = Field(description="Qué pasará al pulsarlo, con destinatario o importe si los hay")


class ShareArgs(Args):
    text: str = Field(min_length=1, max_length=5000)


class NotifyArgs(Args):
    title: Short
    body: str = Field("", max_length=500)


def register(reg: Registry) -> None:
    R, W, C, D = Risk.READ, Risk.WRITE, Risk.CONFIRM, Risk.DESTRUCTIVE
    reg.add(
        Tool("calculate", "Calcula una expresión matemática con exactitud.", CalcArgs, R, calc),
        Tool("weather", "El tiempo: temperatura, lluvia y viento, ahora y hasta 7 días.", WeatherArgs, R, weather),
        Tool("daily_briefing", "Resumen de lo que hay hoy: agenda, recordatorios, tareas y permisos en espera.",
             NoArgs, R, briefing, category="agenda"),
        Tool("memory_save", "Guarda un dato permanente sobre el usuario. Úsala solo si pide recordarlo.",
             MemorySaveArgs, W, memory_save, category="memoria"),
        Tool("memory_search", "Busca en los recuerdos guardados del usuario.", QueryArgs, R, memory_search,
             category="memoria"),
        Tool("memory_update", "Corrige un recuerdo existente, p. ej. al resolver una contradicción.",
             MemoryUpdateArgs, W, memory_update, category="memoria"),
        Tool("memory_suggestions", "Activa o desactiva que BOOTHS proponga qué recordar al acabar una plática. Solo si "
             "el usuario lo pide.", SuggestArgs, W, memory_suggestions, category="memoria"),
        Tool("chat_search", "Busca en conversaciones anteriores con el usuario: lo que se habló, decidió o recomendó. "
             "Úsala antes de decir que no lo recuerdas o de pedirle que lo repita.", ChatSearchArgs, R, chat_search,
             category="memoria"),
        Tool("memory_delete", "Borra para siempre un recuerdo.", IdArgs, D, memory_delete, category="memoria"),
        Tool("calendar_add", "Añade un evento a la agenda de BOOTHS (no a la del teléfono).", EventArgs, W,
             calendar_add, category="agenda"),
        Tool("calendar_list", "Lista los eventos entre dos momentos.", RangeArgs, R, calendar_list, category="agenda"),
        Tool("calendar_delete", "Borra un evento de la agenda.", IdArgs, D, calendar_delete, category="agenda"),
        Tool("reminder_add", "Crea un recordatorio, que avisa en los dispositivos conectados.", ReminderArgs, W,
             reminder_add, category="agenda"),
        Tool("reminder_list", "Lista los recordatorios activos.", NoArgs, R, reminder_list, category="agenda"),
        Tool("reminder_cancel", "Cancela un recordatorio.", IdArgs, W, reminder_cancel, category="agenda"),
        Tool("project_create", "Crea un proyecto con sus tareas, subtareas, dependencias, prioridades y fechas.",
             ProjectArgs, W, project_create, category="proyectos"),
        Tool("project_list", "Lista los proyectos y su avance.", NoArgs, R, project_list, category="proyectos"),
        Tool("project_report", "Informe de avance: hecho, en curso, atrasos, obstáculos y siguiente paso.", IdArgs, R,
             project_report, category="proyectos"),
        Tool("project_schedule", "Propone fechas para las tareas abiertas según dependencias y horas disponibles.",
             ScheduleArgs, R, project_schedule, category="proyectos"),
        Tool("project_status", "Activa, pausa o termina un proyecto.", ProjectStatusArgs, W, project_status,
             category="proyectos"),
        Tool("project_delete", "Borra un proyecto y todas sus tareas.", IdArgs, D, project_delete,
             category="proyectos"),
        Tool("task_create", "Crea una tarea suelta o dentro de un proyecto.", TaskArgs, W, task_create,
             category="proyectos"),
        Tool("task_update", "Cambia el estado u otros datos de una tarea.", TaskUpdateArgs, W, task_update,
             category="proyectos"),
        Tool("task_list", "Lista tareas abiertas, o solo las que se pueden empezar ya.", TaskListArgs, R, task_list,
             category="proyectos"),
        Tool("task_delete", "Borra una tarea.", IdArgs, D, task_delete, category="proyectos"),
        Tool("knowledge_search", "Busca en los documentos y notas del usuario.", QueryArgs, R, knowledge_search,
             external=True, category="conocimiento"),
        Tool("document_list", "Lista documentos y notas guardados.", NoArgs, R, document_list,
             external=True, category="conocimiento"),
        Tool("document_read", "Lee un documento guardado, por partes.", DocumentReadArgs, R, document_read,
             external=True, category="conocimiento"),
        Tool("note_create", "Guarda una nota en la biblioteca.", NoteArgs, W, note_create, category="conocimiento"),
        Tool("document_link", "Relaciona dos documentos.", LinkArgs, W, document_link, category="conocimiento"),
        Tool("document_delete", "Borra un documento de la biblioteca.", IdArgs, D, document_delete,
             category="conocimiento"),
        Tool("research_search", "Busca en internet: la web, Wikipedia y, con scope academico, artículos. Úsala para "
             "problemas, compras, noticias o cualquier dato que pueda haber cambiado. La consulta sale a un buscador "
             "externo: sin datos personales del usuario.",
             ResearchSearchArgs, R, research_search, external=True, category="investigacion"),
        Tool("research_open", "Abre un expediente para una investigación con informe y bibliografía.",
             ResearchOpenArgs, W, research_open, contained=True, category="investigacion"),
        Tool("web_read", "Lee entera una página o PDF público, por ejemplo la mejor de una búsqueda. Con research_id la "
             "guarda como fuente citable.", WebReadArgs,
             R, web_read, external=True, category="investigacion"),
        Tool("research_report", "Guarda el informe de un expediente separando hechos, inferencias e hipótesis. El "
             "sistema comprueba las citas literales; si devuelve problemas, corrígelos o cuéntalos.", ReportArgs, W,
             research_report, contained=True, category="investigacion"),
        Tool("file_list", "Lista los archivos de la carpeta de trabajo.", NoArgs, R, file_list, category="archivos"),
        Tool("file_read", "Lee un archivo de texto de la carpeta de trabajo.", PathArgs, R, file_read, external=True,
             category="archivos"),
        Tool("file_write", "Escribe un archivo de texto en la carpeta de trabajo.", FileWriteArgs, W, file_write,
             category="archivos"),
        Tool("file_delete", "Mueve un archivo a la papelera.", PathArgs, D, file_delete, category="archivos"),
        Tool("job_schedule", "Programa una tarea que BOOTHS hará solo, a una hora, con un gasto máximo.", JobArgs, C,
             job_schedule, category="agentes"),
        Tool("device_alarm", "Pone una alarma en el teléfono.", AlarmArgs, W, category="dispositivo"),
        Tool("device_timer", "Pone un temporizador en el dispositivo.", TimerArgs, W, category="dispositivo"),
        Tool("device_calendar", "Abre el calendario del teléfono con el evento relleno para que el usuario lo guarde.",
             DeviceEventArgs, W, category="dispositivo"),
        Tool("device_map", "Abre el mapa en un lugar o inicia una ruta.", MapArgs, W, category="dispositivo"),
        Tool("device_open_url", "Abre una dirección en el navegador del dispositivo.", OpenUrlArgs, C,
             category="dispositivo"),
        Tool("device_open_app", "Abre una app instalada.", AppArgs, W, category="dispositivo"),
        Tool("device_media_play", "Pone música o audio en una app del teléfono sin abrirla en pantalla. Úsala siempre para "
             "«pon tal canción». Si la app no lo permite, lo dice.", PlayArgs, W, contained=True, category="dispositivo"),
        Tool("device_media_control", "Pausa, sigue, cambia de canción, sube o baja el volumen, o dice qué suena.",
             MediaControlArgs, W, contained=True, external=True, category="dispositivo"),
        # contained: el teléfono solo la acepta en las apps que el usuario activó, y no pulsa botones sensibles con ella.
        Tool("device_screen", "Usa una app del teléfono: la abre, lee la pantalla como lista numerada, toca, escribe y se "
             "desplaza. Cada acción devuelve la pantalla nueva.", ScreenArgs, W, contained=True, external=True,
             category="dispositivo"),
        Tool("device_screen_confirm", "Pulsa un botón con consecuencias (enviar, publicar, comprar, llamar, borrar). El "
             "sistema pide permiso al usuario.", SensitiveTapArgs, C, external=True, category="dispositivo"),
        Tool("device_share", "Abre el menú de compartir con un texto. El usuario elige a quién.", ShareArgs, W,
             category="dispositivo"),
        Tool("device_notify", "Muestra una notificación en el dispositivo.", NotifyArgs, W, category="dispositivo"),
    )  # fmt: skip
