// Paneles: misiones, proyectos, memoria, biblioteca, agenda, sistemas y ajustes.
import { act, api, confirmBox, h, markdown, money, prefs, toast, when } from "./lib.js";
import { actionCard, TOOL_NAMES } from "./chat.js";
import { canListen, canSpeak } from "./voice.js";

const page = (title, ...kids) => h("div", { class: "page" }, h("h1", {}, title), ...kids);
const block = (title, ...kids) => h("section", { class: "block" }, h("h2", {}, title), ...kids);
const empty = (text) => h("p", { class: "muted" }, text);
const field = (label, control, hint) => h("label", { class: "field" }, h("span", {}, label), control, hint && h("small", {}, hint));
const del = (label, path, done) => h("button", { class: "ghost small", onclick: act(async () => {
  if (await confirmBox(`¿Borrar «${label}»?`, "No se puede deshacer.")) { await api("DELETE", path); await done(); }
}) }, "Borrar");
const data = (form) => Object.fromEntries([...new FormData(form)].filter(([, v]) => v !== ""));
const REPEAT = { hourly: "cada hora", daily: "cada día", weekdays: "de lunes a viernes", weekly: "cada semana" };
const repeatSelect = () => h("select", { name: "repeat" }, h("option", { value: "" }, "Una vez"),
  Object.entries(REPEAT).map(([v, t]) => h("option", { value: v }, t[0].toUpperCase() + t.slice(1))));

function dialog(title, ...kids) {
  const d = h("dialog", { class: "box wide", onclose: () => d.remove() }, h("h2", {}, title), ...kids,
    h("div", { class: "row end" }, h("button", { class: "ghost", onclick: () => d.close() }, "Cerrar")));
  document.body.append(d);
  d.showModal();
  return d;
}

export async function missions(render, ctx) {
  const m = await api("GET", "/missions");
  const run = (r) => h("li", {}, h("button", { class: "link grow", onclick: () => ctx.openChat(r.conversation_id) }, r.title),
    h("span", { class: `tag ${r.status}` }, r.status.replace("_", " ")),
    h("span", { class: "muted num" }, r.cost ? money(r.cost) : when(r.finished_at || r.created_at)));
  return page("Misiones",
    block("Permisos pendientes", m.approvals.length ? m.approvals.map((a) => actionCard(a, render)) : empty("Nadie espera nada de ti.")),
    block("En marcha", m.active.length ? h("ul", { class: "list" }, m.active.map((r) => { const li = run(r);
      li.append(h("button", { class: "ghost small", onclick: act(async () => { await api("POST", `/runs/${r.id}/cancel`); await render(); }) }, "Detener")); return li; })) : empty("Todo quieto.")),
    block("Trabajos programados",
      m.jobs.length ? h("ul", { class: "list" }, m.jobs.map((j) => h("li", {}, h("div", { class: "grow" }, h("strong", {}, j.title),
        h("small", {}, `${when(j.next_run)}${j.repeat ? `, ${REPEAT[j.repeat]}` : ""}. Tope ${money(j.max_cost)}. ${j.prompt}`)), del(j.title, `/jobs/${j.id}`, render))))
        : empty("Sin trabajos programados."),
      h("details", { class: "add" }, h("summary", {}, "Programar un trabajo"), h("form", { onsubmit: act(async (e) => {
        const d = data(e.currentTarget);
        await api("POST", "/jobs", { ...d, repeat: d.repeat || null, max_cost: Number(d.max_cost) });
        await render(); }) },
        field("Título", h("input", { name: "title", required: true, maxLength: 300 })),
        field("Qué debe hacer", h("textarea", { name: "prompt", required: true, rows: 3 }), "Lo que necesite permiso se quedará esperándote aquí."),
        field("Primera vez", h("input", { name: "at", type: "datetime-local", required: true })), field("Repetir", repeatSelect()),
        field("Gasto máximo por vez (USD)", h("input", { name: "max_cost", type: "number", min: 0.001, max: 1, step: 0.001, value: 0.05 })),
        h("button", { type: "submit", class: "primary" }, "Programar")))),
    block("Resultados recientes", m.recent.length ? h("ul", { class: "list" }, m.recent.map(run)) : empty("Aún no hay historial.")),
    block("Investigaciones", m.research.length ? h("ul", { class: "list" }, m.research.map((r) => researchRow(r, render))) : empty("Pídeme investigar algo y aparecerá aquí.")),
    m.errors.length ? block("Errores", h("ul", { class: "list" }, m.errors.map((e) => h("li", {}, h("div", { class: "grow" }, h("strong", {}, e.component), h("small", {}, `${when(e.ts)}. ${e.message}`)))))) : null);
}

function researchRow(r, render) {
  return h("li", {}, h("button", { class: "link grow", onclick: act(() => openResearch(r.id)) }, r.title),
    h("span", { class: "muted" }, `${r.sources} fuentes, v${r.version}`), del(r.title, `/research/${r.id}`, render));
}

async function openResearch(id) {
  const r = await api("GET", `/research/${id}`), rep = r.report;
  const claims = (type, title) => { const c = rep.claims.filter((x) => x.type === type);
    return c.length ? [h("h3", {}, title), h("ul", {}, c.map((x) => h("li", {}, `${x.text} ${x.sources.map((n) => `[${n}]`).join("")}`,
      type === "hecho" && h("span", { class: `tag ${x.verified ? "hecha" : "fallida"}` }, x.verified ? "cita comprobada" : "sin verificar"))))] : []; };
  const bullets = (list, title) => list.length ? [h("h3", {}, title), h("ul", {}, list.map((x) => h("li", {}, x)))] : [];
  dialog(r.title, h("p", { class: "muted" }, r.question),
    rep ? [markdown(rep.summary), claims("hecho", "Hechos"), claims("inferencia", "Inferencias"), claims("hipotesis", "Hipótesis"),
      bullets(rep.contradictions, "Contradicciones"), bullets(rep.uncertainties, "Incertidumbres")] : empty("Todavía no hay informe."),
    h("h3", {}, "Fuentes"), h("ol", { class: "sources" }, r.sources.map((s) => h("li", {},
      h("a", { href: /^https?:/.test(s.url) ? s.url : "#", target: "_blank", rel: "noopener noreferrer" }, s.title), ` ${s.publisher}. `,
      h("span", { class: "tag" }, `fiabilidad ${s.credibility.level}`), h("small", {}, `${s.credibility.why}. Consultada ${when(s.accessed_at)}.`)))),
    h("a", { href: `/api/research/${id}/markdown`, download: `${r.title}.md` }, "Descargar informe"));
}

export async function projects(render, ctx) {
  if (ctx.projectId) return project(render, ctx);
  const [list, tasks] = await Promise.all([api("GET", "/projects"), api("GET", "/tasks")]);
  const loose = tasks.filter((t) => !t.project_id);
  return page("Proyectos",
    list.length ? h("div", { class: "grid" }, list.map((p) => h("button", { class: "card project", onclick: () => { ctx.projectId = p.id; render(); } },
      h("h3", {}, p.title), h("p", { class: "muted" }, p.goal), h("progress", { max: 100, value: p.progress, "aria-label": "Avance" }),
      h("small", {}, `${p.done} de ${p.total} tareas. ${p.status}`)))) : empty("Cuéntame un objetivo en la conversación y lo convierto en plan, o créalo aquí."),
    h("form", { class: "inline", onsubmit: act(async (e) => { const p = await api("POST", "/projects", data(e.currentTarget)); ctx.projectId = p.id; await render(); }) },
      h("input", { name: "title", placeholder: "Nuevo proyecto", required: true, "aria-label": "Nombre del proyecto" }),
      h("input", { name: "goal", placeholder: "Objetivo", "aria-label": "Objetivo" }), h("button", { type: "submit", class: "primary" }, "Crear")),
    block("Tareas sueltas", taskList(loose, render), taskForm(null, render)));
}

const taskForm = (projectId, render) => h("form", { class: "inline", onsubmit: act(async (e) => {
  const d = data(e.currentTarget);
  await api("POST", "/tasks", { ...d, priority: Number(d.priority), project_id: projectId });
  await render(); }) },
  h("input", { name: "title", placeholder: "Nueva tarea", required: true, "aria-label": "Nueva tarea" }),
  h("select", { name: "priority", "aria-label": "Prioridad" }, h("option", { value: 1 }, "Alta"), h("option", { value: 2, selected: true }, "Normal"), h("option", { value: 3 }, "Baja")),
  h("input", { name: "due", type: "datetime-local", "aria-label": "Fecha límite" }), h("button", { type: "submit" }, "Añadir"));

function taskList(tasks, render) {
  if (!tasks.length) return empty("Sin tareas.");
  const names = Object.fromEntries(tasks.map((t) => [t.id, t.title]));
  const level = (id) => tasks.filter((t) => (names[t.parent_id] ? t.parent_id : null) === id).map((t) => h("li", { class: `task ${t.status}` },
    h("div", { class: "taskrow" },
      h("input", { type: "checkbox", checked: t.status === "hecha", "aria-label": `Hecha: ${t.title}`, onchange: async (e) => {
        try { await api("PATCH", `/tasks/${t.id}`, { status: e.target.checked ? "hecha" : "pendiente" }); } catch (err) { toast(err.message, "error"); }
        await render(); } }),
      h("div", { class: "grow" }, h("span", { class: "tasktitle" }, t.title),
        h("small", {}, [t.priority === 1 && "prioridad alta", t.due && `${t.overdue ? "venció" : "para"} ${when(t.due)}`,
          t.waiting_for.length && `espera a: ${t.waiting_for.map((d) => names[d] || "otra tarea").join(", ")}`, t.notes].filter(Boolean).join(". "))),
      h("select", { "aria-label": `Estado de ${t.title}`, onchange: async (e) => {
        try { await api("PATCH", `/tasks/${t.id}`, { status: e.target.value }); } catch (err) { toast(err.message, "error"); }
        await render(); } }, ["pendiente", "en_curso", "bloqueada", "hecha", "descartada"].map((s) => h("option", { value: s, selected: s === t.status }, s.replace("_", " ")))),
      del(t.title, `/tasks/${t.id}`, render)),
    level(t.id).length ? h("ul", { class: "tasks" }, level(t.id)) : null));
  return h("ul", { class: "tasks" }, level(null));
}

async function project(render, ctx) {
  let p;
  try { p = await api("GET", `/projects/${ctx.projectId}`); } catch { ctx.projectId = null; return projects(render, ctx); }
  const back = async () => { ctx.projectId = null; await render(); };
  const r = p.report;
  return page(p.title, h("div", { class: "row" }, h("button", { class: "ghost small", onclick: back }, "Todos los proyectos"),
    h("select", { "aria-label": "Estado del proyecto", onchange: async (e) => { await api("PATCH", `/projects/${p.id}`, { status: e.target.value }); await render(); } },
      ["activo", "pausado", "terminado"].map((s) => h("option", { selected: s === p.status }, s))), del(p.title, `/projects/${p.id}`, back)),
    p.goal && h("p", { class: "goal" }, p.goal), h("progress", { max: 100, value: p.progress, "aria-label": "Avance" }), h("small", {}, `${p.done} de ${p.total} tareas, ${p.progress} %`),
    r.next.length ? block("Siguiente paso", h("p", {}, r.next[0])) : null,
    r.obstacles.length ? block("Obstáculos", h("ul", {}, r.obstacles.map((o) => h("li", {}, o.waiting_for.length ? `${o.title}: espera a ${o.waiting_for.join(", ")}` : `${o.title}: bloqueada. ${o.notes}`)))) : null,
    block("Tareas", taskList(p.tasks, render), taskForm(p.id, render)));
}

export async function memory(render) {
  const list = await api("GET", "/memories");
  const names = Object.fromEntries(list.map((m) => [m.id, m]));
  const row = (m) => h("li", {}, h("div", { class: "grow" }, h("strong", {}, m.subject), h("p", {}, m.content),
    m.conflicts.length ? h("p", { class: "notice" }, "Puede contradecir: ", m.conflicts.map((c) => names[c]?.content).filter(Boolean).join("; ")) : null,
    h("small", {}, `${m.kind}, ${when(m.updated_at)}`)),
    m.status === "pendiente" && h("button", { class: "primary small", onclick: act(async () => { await api("PATCH", `/memories/${m.id}`, { status: "activa" }); await render(); }) }, "Conservar"),
    h("button", { class: "ghost small", onclick: act(async () => {
      const text = h("textarea", { rows: 4, value: m.content });
      const d = dialog(m.subject, text, h("button", { class: "primary", onclick: act(async () => { await api("PATCH", `/memories/${m.id}`, { content: text.value.trim() }); d.close(); await render(); }) }, "Guardar cambio"));
    }) }, "Editar"), del(m.subject, `/memories/${m.id}`, render));
  const pending = list.filter((m) => m.status === "pendiente"), active = list.filter((m) => m.status === "activa");
  return page("Memoria", h("p", { class: "muted" }, "Solo guardo lo que me pides. Lo demás lo propongo aquí y tú decides."),
    pending.length ? block("Por aprobar", h("ul", { class: "list" }, pending.map(row))) : null,
    block("Lo que recuerdo", active.length ? h("ul", { class: "list" }, active.map(row)) : empty("Nada todavía. Dime «recuerda que…».")),
    block("Añadir", h("form", { onsubmit: act(async (e) => { await api("POST", "/memories", data(e.currentTarget)); await render(); }) },
      field("Tipo", h("select", { name: "kind" }, ["dato", "preferencia", "perfil", "objetivo", "proyecto"].map((k) => h("option", {}, k)))),
      field("Tema", h("input", { name: "subject", required: true })), field("Qué recordar", h("textarea", { name: "content", required: true, rows: 2 })),
      h("button", { type: "submit", class: "primary" }, "Guardar"))));
}

export async function library(render) {
  const [docs, m, files] = await Promise.all([api("GET", "/documents"), api("GET", "/missions"), api("GET", "/files")]);
  const results = h("div");
  const open = (id) => act(async () => {
    const d = await api("GET", `/documents/${id}`);
    dialog(d.title, d.status === "error" ? h("p", { class: "notice" }, d.error) : h("pre", { class: "doc" }, d.text.slice(0, 20000), d.text.length > 20000 ? "\n…" : ""),
      d.links.length ? [h("h3", {}, "Relacionado"), h("ul", {}, d.links.map((l) => h("li", {}, `${l.title} (${l.label})`)))] : null);
  });
  const file = h("input", { type: "file", multiple: true, hidden: true, accept: ".pdf,.docx,.txt,.md,.csv,.json,.html,image/*", onchange: async () => {
    for (const f of file.files) {
      const body = new FormData();
      body.append("file", f);
      try { const d = await api("POST", "/documents", body);
        toast(d.duplicate ? `${f.name} ya estaba.` : d.status === "procesado" ? `${f.name}: leído.` : `${f.name}: ${d.error}`, d.status === "error" ? "error" : "info");
      } catch (e) { toast(e.message, "error"); }
    }
    await render();
  } });
  return page("Biblioteca",
    h("form", { class: "inline", onsubmit: act(async (e) => {
      const q = data(e.currentTarget).q, found = await api("GET", `/documents?q=${encodeURIComponent(q)}`);
      results.replaceChildren(found.length ? h("ul", { class: "list" }, found.map((r) => h("li", {}, h("div", { class: "grow" }, h("button", { class: "link", onclick: open(r.document_id) }, r.title), h("p", {}, r.text.slice(0, 260)))))) : empty("Nada con eso."));
    }) }, h("input", { name: "q", type: "search", placeholder: "Buscar en tus documentos", required: true, "aria-label": "Buscar" }), h("button", { type: "submit" }, "Buscar")), results,
    block("Documentos y notas", docs.length ? h("ul", { class: "list" }, docs.map((d) => h("li", {}, h("div", { class: "grow" }, h("button", { class: "link", onclick: open(d.id) }, d.title),
      h("small", {}, d.status === "error" ? `No leído: ${d.error}` : `${d.kind}, ${d.chars.toLocaleString()} caracteres${d.tags.length ? `. ${d.tags.join(", ")}` : ""}`)),
      d.status === "error" && h("span", { class: "tag fallida" }, "no leído"), del(d.title, `/documents/${d.id}`, render)))) : empty("Vacía. Sube un PDF, un DOCX, texto o una foto de un documento."),
      h("div", { class: "row" }, file, h("button", { class: "primary", onclick: () => file.click() }, "Subir archivos")),
      h("details", { class: "add" }, h("summary", {}, "Escribir una nota"), h("form", { onsubmit: act(async (e) => {
        const d = data(e.currentTarget);
        await api("POST", "/notes", { title: d.title, text: d.text, tags: (d.tags || "").split(",").map((t) => t.trim()).filter(Boolean) });
        await render(); }) }, field("Título", h("input", { name: "title", required: true })), field("Texto", h("textarea", { name: "text", rows: 5, required: true })),
        field("Etiquetas", h("input", { name: "tags" }), "Separadas por comas"), h("button", { type: "submit", class: "primary" }, "Guardar nota")))),
    block("Investigaciones", m.research.length ? h("ul", { class: "list" }, m.research.map((r) => researchRow(r, render))) : empty("Ninguna todavía.")),
    block("Archivos de trabajo", files.length ? h("ul", { class: "list" }, files.map((f) => h("li", {}, h("a", { class: "grow", href: `/api/files/${f.path.split("/").map(encodeURIComponent).join("/")}`, download: f.path.split("/").pop() }, f.path), h("span", { class: "muted num" }, `${f.bytes} B`)))) : empty("Aquí aparecen los archivos que escriba BOOTHS.")));
}

export async function agenda(render) {
  const a = await api("GET", "/agenda");
  return page("Agenda",
    block("Eventos", a.events.length ? h("ul", { class: "list" }, a.events.map((e) => h("li", {}, h("div", { class: "grow" }, h("strong", {}, e.title), h("small", {}, [when(e.starts_at), e.location, e.notes].filter(Boolean).join(". "))), del(e.title, `/events/${e.id}`, render)))) : empty("Nada a la vista."),
      h("form", { class: "inline", onsubmit: act(async (e) => { const r = await api("POST", "/events", data(e.currentTarget)); if (r.overlaps.length) toast(`Se cruza con: ${r.overlaps.join(", ")}`); await render(); }) },
        h("input", { name: "title", placeholder: "Evento", required: true, "aria-label": "Evento" }), h("input", { name: "start", type: "datetime-local", required: true, "aria-label": "Empieza" }), h("button", { type: "submit" }, "Añadir")),
      h("a", { href: "/api/agenda.ics", download: "booths.ics" }, "Exportar a otro calendario (.ics)")),
    block("Recordatorios", a.reminders.length ? h("ul", { class: "list" }, a.reminders.map((r) => h("li", {}, h("div", { class: "grow" }, h("strong", {}, r.text), h("small", {}, `${when(r.due_at)}${r.repeat ? `, ${REPEAT[r.repeat]}` : ""}`)), del(r.text, `/reminders/${r.id}`, render)))) : empty("Ninguno activo."),
      h("form", { class: "inline", onsubmit: act(async (e) => { const d = data(e.currentTarget); await api("POST", "/reminders", { ...d, repeat: d.repeat || null }); await render(); }) },
        h("input", { name: "text", placeholder: "Recordarme", required: true, "aria-label": "Recordatorio" }), h("input", { name: "at", type: "datetime-local", required: true, "aria-label": "Cuándo" }), repeatSelect(), h("button", { type: "submit" }, "Añadir"))));
}

const LEVELS = { operativa: "Operativa", conectada: "Conectada", implementada: "Sin configurar", error: "Con error" };
export async function systems(render, ctx) {
  const c = await api("GET", "/costs");
  const list = h("ul", { class: "list diag" }, h("li", {}, empty("Comprobando de verdad cada pieza…")));
  api("POST", "/diagnostics").then((d) => list.replaceChildren(...d.map((x) => h("li", {}, h("span", { class: `dot ${x.level}` }), h("div", { class: "grow" }, h("strong", {}, x.name), h("small", {}, x.detail)), h("span", { class: `tag ${x.level}` }, LEVELS[x.level]))))).catch((e) => list.replaceChildren(h("li", {}, e.message)));
  const meter = (label, spent, budget) => h("div", { class: "meter" }, h("span", {}, label), h("strong", { class: "num" }, `${money(spent)} de ${money(budget)}`),
    h("progress", { max: Math.max(budget, 1e-6), value: Math.min(spent, budget), "aria-label": label }));
  return page("Sistemas",
    block("Gasto", h("div", { class: "grid" }, meter("Hoy", c.day.cost, c.budget.daily), meter("Este mes", c.month.cost, c.budget.monthly)),
      h("p", { class: "muted" }, `${c.month.requests} solicitudes este mes, ${c.month.input_tokens.toLocaleString()} tokens de entrada y ${c.month.output_tokens.toLocaleString()} de salida. ${c.cache_hits} respuestas servidas de la caché.`
        + (c.month.estimated ? ` ${c.month.estimated} con consumo estimado.` : "") + ` Precios del ${c.prices_date}; manda la factura de tu proveedor.`),
      c.by_model.length ? h("table", {}, h("thead", {}, h("tr", {}, ["Modelo", "Usos", "Coste"].map((t) => h("th", {}, t)))), h("tbody", {}, c.by_model.map((m) => h("tr", {}, h("td", {}, m.model), h("td", { class: "num" }, m.requests), h("td", { class: "num" }, money(m.cost)))))) : null,
      c.by_tool.length ? h("details", { class: "add" }, h("summary", {}, "Herramientas usadas"), h("ul", {}, c.by_tool.map((t) => h("li", {}, `${TOOL_NAMES[t.tool] || t.tool}: ${t.uses}`)))) : null),
    block("Diagnóstico", list, h("button", { onclick: act(render) }, "Repetir")),
    block("Tus datos", h("div", { class: "row" }, h("button", { onclick: act(async () => { const b = await api("POST", "/backup"); toast(`Copia creada: ${b.file}`); }) }, "Crear copia de seguridad"),
      h("a", { class: "button", href: "/api/export", download: "booths-export.json" }, "Exportar todo")),
      h("details", { class: "add", ontoggle: async (e) => { if (!e.target.open || e.target.dataset.done) return; e.target.dataset.done = 1;
        const rows = await api("GET", "/audit"); e.target.append(h("ul", { class: "list" }, rows.map((r) => h("li", {}, h("small", {}, `${when(r.ts)} · ${r.actor} · ${r.event} ${r.detail}`))))); } }, h("summary", {}, "Registro de operaciones"))));
}

export async function settings(render, ctx) {
  const [s, sessions, me, tools] = await Promise.all([api("GET", "/settings"), api("GET", "/sessions"), api("GET", "/me"), api("GET", "/tools")]);
  const save = act(async (e) => {
    const f = e.currentTarget, out = {};
    for (const el of f.elements) if (el.name) out[el.name] = el.type === "checkbox" ? el.checked : el.type === "number" ? Number(el.value) : el.dataset.list ? el.value.split(",") : el.value;
    await api("PATCH", "/settings", out);
    toast("Guardado.");
    ctx.refresh();
  });
  const text = (name, label, hint, type = "text") => field(label, h("input", { name, type, value: s[name] }), hint);
  const num = (name, label, step, hint) => field(label, h("input", { name, type: "number", min: 0, step, value: s[name] }), hint);
  const pick = (name, label, opts, hint) => field(label, h("select", { name }, Object.entries(opts).map(([v, t]) => h("option", { value: v, selected: s[name] === v }, t))), hint);
  const secret = (name, label, hint) => h("form", { class: "inline", autocomplete: "off", onsubmit: act(async (e) => { const f = e.currentTarget; await api("PUT", `/secrets/${name}`, { value: data(f).value }); f.reset(); toast("Clave guardada y cifrada."); await render(); ctx.refresh(); }) },
    field(label, h("input", { name: "value", type: "password", autocomplete: "off", required: true, placeholder: s.secrets.includes(name) ? "Guardada. Escribe otra para cambiarla" : "Sin clave" }), hint),
    h("button", { type: "submit", class: "primary" }, "Guardar"), s.secrets.includes(name) && del("la clave", `/secrets/${name}`, async () => { await render(); ctx.refresh(); }));
  const voices = canSpeak ? speechSynthesis.getVoices().filter((v) => v.lang.toLowerCase().startsWith("es")) : [];
  const range = (k, label, min, max, d) => field(label, h("input", { type: "range", min, max, step: 0.05, value: prefs.get(k, d), oninput: (e) => prefs.set(k, Number(e.target.value)) }));
  const trusted = tools.filter((t) => t.risk === "sensible");
  const orders = [["gemini,compatible,anthropic", "Gemini, y los demás de reserva"], ["gemini", "Solo Gemini"], ["compatible,gemini,anthropic", "Mi modelo propio, y los demás de reserva"], ["compatible", "Solo mi modelo propio"], ["anthropic,gemini,compatible", "Claude, y los demás de reserva"]];
  if (!orders.some(([v]) => v === s.provider_order.join())) orders.unshift([s.provider_order.join(), "Como está ahora"]);
  return page("Ajustes",
    block("Cerebro", secret("gemini_api_key", "Clave de la API de Gemini", "Gratis y sin tarjeta en aistudio.google.com/apikey. Se guarda cifrada en tu servidor."),
      h("p", { class: "muted" }, "En el nivel gratuito, Google puede usar lo que envías para mejorar sus productos, puede leerlo una persona, y pide no enviar información personal, confidencial ni delicada. BOOTHS envía tus mensajes y los recuerdos y documentos que hagan falta. Para lo privado, usa un modelo propio."),
      h("form", { onsubmit: save }, pick("gemini_brain", "Modelo de Gemini", { auto: "Automático: el más capaz, y uno ligero para órdenes sueltas", "gemini-helium": "Helium", "gemini-4-hydrogen": "Hydrogen", "gemini-3.8-flash": "3.8 Flash", "gemini-3.6-flash": "3.6 Flash", "gemini-3.5-flash-lite": "3.5 Flash-Lite, el más ligero", "gemini-2.5-flash-lite": "2.5 Flash-Lite, solo si ya usabas Gemini 2.5" }, "Cada modelo tiene su propia cuota gratis. Si el tuyo se agota o está saturado, sigue otro."),
        h("label", { class: "check" }, h("input", { type: "checkbox", name: "gemini_paid", checked: s.gemini_paid }), "Mi proyecto de Google tiene la facturación activada (contar su coste)"),
        field("Quién responde", h("select", { name: "provider_order", "data-list": "1" }, orders.map(([v, t]) => h("option", { value: v, selected: s.provider_order.join() === v }, t))), "Los que no tengan clave o dirección se saltan. Claude siempre cobra, dentro de tus topes."),
        h("button", { type: "submit", class: "primary" }, "Guardar"))),
    block("Claude, opcional y de pago", secret("anthropic_api_key", "Clave de la API de Claude", "Se crea en platform.claude.com y se paga aparte: la suscripción a Claude no la incluye. Se guarda cifrada en tu servidor."),
      h("form", { onsubmit: save }, pick("mode", "Modo de gasto", { economico: "Económico: Haiku y poco contexto", equilibrado: "Equilibrado: Sonnet para lo difícil", maximo: "Máximo: Sonnet y Opus" }, "En económico, di «piensa a fondo» cuando quieras subir de nivel."),
        num("daily_budget", "Tope diario (USD)", 0.01), num("monthly_budget", "Tope mensual (USD)", 0.1), num("run_budget", "Tope por tarea (USD)", 0.01, "Se comprueba antes de cada llamada. Al llegar al tope, BOOTHS usa el modelo gratuito o el modo limitado."),
        h("button", { type: "submit", class: "primary" }, "Guardar"))),
    block("Modelo propio", h("p", { class: "muted" }, "Ollama en tu equipo (http://localhost:11434/v1) no cuesta nada ni saca tus datos. También vale cualquier servicio compatible con /chat/completions; en los niveles gratuitos en la nube, el proveedor puede usar lo que envíes."),
      h("form", { onsubmit: save }, text("compatible_url", "Dirección"), text("compatible_model", "Modelo"), text("compatible_embeddings", "Modelo de embeddings", "Opcional. Activa la búsqueda por significado, p. ej. nomic-embed-text"),
        h("label", { class: "check" }, h("input", { type: "checkbox", name: "compatible_vision", checked: s.compatible_vision }), "Este modelo entiende imágenes"),
        num("compatible_price_in", "Precio de entrada (USD por millón de tokens)", 0.01), num("compatible_price_out", "Precio de salida", 0.01),
        h("button", { type: "submit", class: "primary" }, "Guardar")), secret("compatible_api_key", "Clave", "Solo si el servicio la pide.")),
    block("Sobre ti", h("p", { class: "muted" }, "Lo que BOOTHS tiene en cuenta al hablar contigo. Se guarda en tu servidor y viaja con cada mensaje al modelo que uses, salvo con el teléfono bloqueado. No le da permisos."),
      h("form", { onsubmit: save }, field("Tu perfil", h("textarea", { name: "profile", rows: 10, maxlength: 20000 }, s.profile), "Escribe o pega quién eres, en qué andas y cómo quieres que te trate."), h("label", { class: "check" }, h("input", { type: "checkbox", name: "learn", checked: s.learn }), "Al acabar una plática, proponerme qué recordar. Tú decides en Memoria"),
        h("button", { type: "submit", class: "primary" }, "Guardar"))),
    block("Trato", h("form", { onsubmit: save }, text("user_name", "Cómo te llamo"), text("timezone", "Zona horaria"), pick("humor", "Humor", { bajo: "Bajo", normal: "Normal", alto: "Alto" }),
      text("searxng_url", "Buscador propio (SearXNG)", "Opcional. Añade resultados de la web abierta."), h("button", { type: "submit", class: "primary" }, "Guardar"))),
    block("Búsqueda en internet", h("p", { class: "muted" }, "BOOTHS busca con Tavily, y en Wikipedia. Sin clave el límite es por conexión a internet, y con datos móviles la compartes con más gente: con la tuya va mejor. Tavily recibe lo que se busca."),
      secret("tavily_api_key", "Clave de Tavily", "Gratis y sin tarjeta, en tavily.com: 1000 búsquedas al mes.")),
    block("Voz de BOOTHS en el teléfono", h("form", { onsubmit: save }, pick("voice", "Voz", { Algenib: "Algenib, rasposa", Charon: "Charon, serena", Umbriel: "Umbriel, relajada", Zubenelgenubi: "Zubenelgenubi, informal", Gacrux: "Gacrux, madura", Sulafat: "Sulafat, cálida", telefono: "La del teléfono" }, "La lee Gemini. Sin cuota o sin internet, habla la voz del teléfono."),
      pick("talk_level", "En una plática", { llamado: "Solo si lo nombran", justo: "Cuando aporte algo", activo: "Participa como uno más" }), h("button", { type: "submit", class: "primary" }, "Guardar"))),
    block("Voz en este navegador", h("p", { class: "muted" }, canListen ? "El reconocimiento lo hace tu navegador. Chrome envía el audio a Google; en la app Android puede hacerse en el teléfono." : "Este navegador no reconoce voz."),
      voices.length ? field("Voz", h("select", { onchange: (e) => prefs.set("voice", e.target.value) }, voices.map((v) => h("option", { value: v.voiceURI, selected: v.voiceURI === prefs.get("voice", "") }, v.name)))) : null,
      range("rate", "Velocidad", 0.6, 1.6, 1), range("pitch", "Tono", 0.5, 1.5, 0.9), range("volume", "Volumen", 0, 1, 1),
      h("div", { class: "row" }, h("button", { onclick: () => ctx.testVoice() }, "Probar voz"),
        "Notification" in window && Notification.permission !== "granted" ? h("button", { onclick: act(async () => { const p = await Notification.requestPermission(); toast(p === "granted" ? "Notificaciones activadas." : "Sin permiso para notificar."); }) }, "Activar notificaciones") : null)),
    trusted.length ? block("Confianza", h("p", { class: "muted" }, "Acciones que puedes dejar de confirmar cada vez. Borrar siempre se confirma, y también cualquier cambio después de leer contenido externo."),
      trusted.map((t) => h("label", { class: "check" }, h("input", { type: "checkbox", checked: s.trusted_tools.includes(t.name), onchange: async (e) => {
        const next = e.target.checked ? [...s.trusted_tools, t.name] : s.trusted_tools.filter((x) => x !== t.name);
        try { s.trusted_tools = (await api("PATCH", "/settings", { trusted_tools: next })).trusted_tools; } catch (err) { toast(err.message, "error"); } } }), TOOL_NAMES[t.name] || t.name))) : null,
    block("Dispositivos", h("ul", { class: "list" }, sessions.map((x) => h("li", {}, h("div", { class: "grow" }, h("strong", {}, x.name, x.id === me.id ? " (este)" : ""), h("small", {}, `Última vez ${when(x.last_seen)}`)),
      h("button", { class: "ghost small", onclick: act(async () => { if (await confirmBox("¿Desconectar?", `${x.name} dejará de tener acceso.`, "Desconectar")) { await api("DELETE", `/sessions/${x.id}`); await render(); } }) }, "Desconectar")))),
      h("button", { onclick: act(async () => { const c = await api("POST", "/sessions/code"); dialog("Emparejar otro dispositivo", h("p", { class: "code" }, `${c.code.slice(0, 4)}-${c.code.slice(4)}`), h("p", { class: "muted" }, `Vale ${c.minutes} minutos y un solo uso.`)); }) }, "Añadir dispositivo")));
}
