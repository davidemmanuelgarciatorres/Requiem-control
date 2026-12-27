import { act, api, h, markdown, money, prefs, toast } from "./lib.js";
import { CoreVisual } from "./core.js";
import { capabilities, deviceControl } from "./device.js";
import { Voice, canListen } from "./voice.js";

export const TOOL_NAMES = {
  calculate: "Calcular", weather: "Ver el tiempo", daily_briefing: "Revisar el día", memory_save: "Guardar recuerdo", memory_search: "Buscar en memoria",
  chat_search: "Buscar en lo que hablamos", memory_suggestions: "Proponer recuerdos",
  memory_update: "Corregir recuerdo", memory_delete: "Borrar recuerdo", calendar_add: "Añadir evento", calendar_list: "Ver agenda",
  calendar_delete: "Borrar evento", reminder_add: "Crear recordatorio", reminder_list: "Ver recordatorios",
  reminder_cancel: "Cancelar recordatorio", project_create: "Crear proyecto", project_list: "Ver proyectos",
  project_report: "Informe de proyecto", project_schedule: "Calcular calendario", project_status: "Cambiar proyecto",
  project_delete: "Borrar proyecto", task_create: "Crear tarea", task_update: "Actualizar tarea", task_list: "Ver tareas",
  task_delete: "Borrar tarea", knowledge_search: "Buscar en biblioteca", document_list: "Ver documentos",
  document_read: "Leer documento", note_create: "Crear nota", document_link: "Relacionar documentos",
  document_delete: "Borrar documento", research_search: "Buscar fuentes", research_open: "Abrir investigación",
  web_read: "Leer página", research_report: "Guardar informe", file_list: "Ver archivos", file_read: "Leer archivo",
  file_write: "Escribir archivo", file_delete: "Borrar archivo", job_schedule: "Programar trabajo", device_alarm: "Poner alarma",
  device_timer: "Temporizador", device_calendar: "Evento en el teléfono", device_map: "Mapa", device_open_url: "Abrir enlace",
  device_open_app: "Abrir app", device_media_play: "Poner música", device_media_control: "Controlar la música", device_screen: "Usar una app", device_screen_confirm: "Pulsar un botón con consecuencias", device_share: "Compartir", device_notify: "Notificación",
};
const STATUS = { pendiente: "espera tu permiso", dispositivo: "en el dispositivo", aprobada: "en cola", ejecutando: "en marcha",
  hecha: "hecho", fallida: "falló", rechazada: "rechazado", caducada: "caducó", cancelada: "cancelado", interrumpida: "interrumpido" };

const FIELDS = { seconds: "Segundos", time: "Hora", label: "Nombre", title: "Título", text: "Texto", at: "Cuándo", start: "Empieza", end: "Termina",
  location: "Lugar", notes: "Notas", repeat: "Se repite", query: "Búsqueda", navigate: "Navegar", url: "Enlace", name: "Nombre", body: "Mensaje",
  subject: "Tema", content: "Contenido", kind: "Tipo", goal: "Objetivo", status: "Estado", priority: "Prioridad", due: "Fecha límite",
  expression: "Operación", path: "Archivo", prompt: "Encargo", max_cost: "Tope (USD)", tags: "Etiquetas", question: "Pregunta", hour: "Hora",
  minute: "Minuto", app: "App", days: "Días", tasks: "Tareas" };
const describe = (input) => Object.entries(input).filter(([k, v]) => k !== "id" && v !== null && v !== "" && !(Array.isArray(v) && !v.length))
  .map(([k, v]) => h("div", {}, h("dt", {}, FIELDS[k] || k.replaceAll("_", " ")), h("dd", {}, typeof v === "object" ? JSON.stringify(v) : String(v))));

export function actionCard(a, after) {
  const decide = (approve) => act(async () => { await api("POST", `/actions/${a.id}/decision`, { approve }); after?.(); });
  if (a.status === "pendiente") {
    return h("section", { class: "card ask", "data-action": a.id },
      h("h3", {}, TOOL_NAMES[a.tool] || a.tool), a.run_title && h("p", { class: "muted" }, a.run_title),
      h("p", {}, a.reason), h("dl", {}, describe(a.input)),
      h("div", { class: "row" },
        h("button", { class: a.risk === "destructiva" ? "danger" : "primary", onclick: decide(true) }, a.risk === "destructiva" ? "Sí, borrar" : "Autorizar"),
        h("button", { class: "ghost", onclick: decide(false) }, "Rechazar")));
  }
  if (a.status === "dispositivo") {
    return h("section", { class: "card ask", "data-action": a.id }, h("h3", {}, TOOL_NAMES[a.tool] || a.tool),
      h("dl", {}, describe(a.input)), deviceControl(a));
  }
  const bad = ["fallida", "caducada", "interrumpida"].includes(a.status);
  return h("details", { class: `step ${bad ? "bad" : a.status === "hecha" ? "ok" : ""}`, "data-action": a.id },
    h("summary", {}, TOOL_NAMES[a.tool] || a.tool, h("span", {}, STATUS[a.status] || a.status)),
    h("dl", {}, describe(a.input)), a.result && h("pre", {}, JSON.stringify(a.result, null, 1).slice(0, 3000)));
}

export class ChatView {
  constructor({ onchange }) {
    this.onchange = onchange;
    this.conversation = prefs.get("conversation", null);
    this.images = [];
    this.run = null;
    this.canvas = h("canvas", { class: "core", "aria-hidden": "true" });
    this.stateLabel = h("p", { class: "state", role: "status" }, "");
    this.log = h("div", { class: "log" });
    this.thumbs = h("div", { class: "thumbs" });
    this.input = h("textarea", { rows: 1, placeholder: "Dime", "aria-label": "Mensaje para BOOTHS", oninput: () => this.grow(),
      onkeydown: (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing && matchMedia("(pointer: fine)").matches) { e.preventDefault(); this.form.requestSubmit(); } } });
    this.file = h("input", { type: "file", accept: "image/*", hidden: true, onchange: () => this.attach([...this.file.files]) });
    this.mic = h("button", { type: "button", class: "round mic", "aria-label": "Hablar", onclick: () => this.toggleMic() }, icon("mic"));
    this.free = h("button", { type: "button", class: "chip", "aria-pressed": "false", onclick: () => this.toggleFree() }, "Manos libres");
    this.mute = h("button", { type: "button", class: "chip", "aria-pressed": String(prefs.get("speak", false)), onclick: () => this.toggleSpeak() }, "Leer en voz alta");
    this.stop = h("button", { type: "button", class: "chip stop", hidden: true, onclick: act(() => this.cancel()) }, "Detener");
    this.form = h("form", { class: "composer", onsubmit: act(async () => { const t = this.input.value.trim(); if (t || this.images.length) await this.send(t); }) },
      h("div", { class: "chips" }, this.free, this.mute, this.stop), this.thumbs,
      h("div", { class: "bar" },
        h("button", { type: "button", class: "round", "aria-label": "Adjuntar imagen", onclick: () => this.file.click() }, icon("image")),
        this.file, this.input, this.mic, h("button", { type: "submit", class: "round send", "aria-label": "Enviar" }, icon("send"))));
    this.titleEl = h("button", { class: "conversation", onclick: act(() => this.pick()) }, "Conversación nueva");
    this.root = h("div", { class: "chat" },
      h("header", { class: "top" }, this.titleEl, h("button", { class: "ghost small", onclick: () => this.fresh() }, "Nueva")),
      h("div", { class: "scroll" }, h("button", { class: "corebtn", "aria-label": "Hablar o callar", onclick: () => this.toggleMic() }, this.canvas), this.stateLabel, this.log),
      this.form);
    this.scroller = this.root.querySelector(".scroll");
    this.visual = new CoreVisual(this.canvas);
    this.voice = new Voice({
      onstate: (s) => { this.voiceState = s; this.paint(); },
      onpartial: (t) => { this.input.value = t; this.grow(); },
      onfinal: (t) => { this.input.value = ""; this.spoken = true; this.send(t).catch((e) => toast(e.message, "error")); },
      onerror: (m) => { this.voice.handsFree = false; toast(m, "error"); this.paint(); },
    });
    this.mic.hidden = this.free.hidden = !canListen;
    this.paint();
  }

  grow() { this.input.style.height = "auto"; this.input.style.height = Math.min(this.input.scrollHeight, 160) + "px"; }
  paint() {
    const run = this.run?.status;
    const s = this.voiceState === "listening" ? "listening" : this.voiceState === "speaking" ? "speaking"
      : run === "esperando" ? "waiting" : run === "en_marcha" ? "thinking" : this.failed ? "error" : "idle";
    this.visual.set(s);
    this.stateLabel.textContent = { listening: "Te escucho", speaking: "Hablando. Toca para callarme", waiting: "Necesito tu respuesta",
      thinking: "En ello", error: "Algo falló", idle: "" }[s];
    this.mic.classList.toggle("on", s === "listening");
    this.stop.hidden = !run;
    this.free.setAttribute("aria-pressed", String(Boolean(this.voice.handsFree)));
    this.root.classList.toggle("empty", !this.log.childElementCount);
  }
  toggleMic() {
    if (this.voice.speaking) { this.voice.shutUp(); this.voice.handsFree = false; this.paint(); }
    else if (this.voice.listening) this.voice.stopListening();
    else if (canListen) this.voice.listen();
    else this.input.focus();
  }
  toggleFree() {
    this.voice.handsFree = !this.voice.handsFree;
    this.voice.silences = 0;
    if (this.voice.handsFree) this.voice.listen(); else this.voice.stopListening();
    this.paint();
  }
  toggleSpeak() {
    const on = !prefs.get("speak", false);
    prefs.set("speak", on);
    this.mute.setAttribute("aria-pressed", String(on));
    if (!on) this.voice.shutUp();
  }

  async attach(files) {
    this.file.value = "";
    for (const f of files.slice(0, 4 - this.images.length)) {
      const body = new FormData();
      body.append("file", f);
      try {
        const { image } = await api("POST", "/images", body);
        this.images.push(image);
        const t = h("button", { type: "button", "aria-label": "Quitar imagen", onclick: () => { this.images = this.images.filter((x) => x !== image); t.remove(); } },
          h("img", { src: `/api/images/${image}`, alt: "Imagen adjunta" }));
        this.thumbs.append(t);
      } catch (e) { toast(e.message, "error"); }
    }
  }

  fresh() {
    this.voice.shutUp();
    this.source = null;
    this.run = null;
    this.failed = false;
    this.conversation = null;
    prefs.set("conversation", null);
    this.log.replaceChildren();
    this.titleEl.textContent = "Conversación nueva";
    this.paint();
    this.input.focus();
  }

  async open(id) {
    this.source = null;
    this.run = null;
    const c = await api("GET", `/conversations/${id}`);
    this.conversation = id;
    prefs.set("conversation", id);
    this.titleEl.textContent = c.title;
    this.log.replaceChildren(...c.messages.map((m) => this.bubble(m)));
    if (c.active_run) this.follow(c.active_run);
    this.paint();
    this.bottom(true);
  }

  async pick() {
    const list = await api("GET", "/conversations");
    if (!list.length) { toast("Todavía no hay conversaciones."); return; }
    const d = h("dialog", { class: "box", onclose: () => d.remove() }, h("h2", {}, "Conversaciones"),
      h("ul", { class: "list" }, list.map((c) => h("li", {},
        h("button", { class: "link grow", onclick: act(async () => { d.close(); await this.open(c.id); }) }, c.title),
        h("button", { class: "ghost small", "aria-label": `Borrar ${c.title}`, onclick: act(async (e) => {
          const row = e.currentTarget.closest("li");
          if (e.currentTarget.dataset.sure) { await api("DELETE", `/conversations/${c.id}`); row.remove(); if (c.id === this.conversation) this.fresh(); }
          else { e.currentTarget.dataset.sure = "1"; e.currentTarget.textContent = "¿Seguro?"; }
        }) }, "Borrar")))),
      h("div", { class: "row end" }, h("button", { class: "ghost", onclick: () => d.close() }, "Cerrar")));
    document.body.append(d);
    d.showModal();
  }

  bubble(m) {
    const meta = m.meta || {};
    const info = m.role === "assistant" && [
      meta.model, meta.cost > 0 && money(meta.cost),
      ...[...new Set(meta.tools || [])].map((t) => TOOL_NAMES[t] || t)].filter(Boolean).join(" · ");
    return h("article", { class: `msg ${m.role} ${meta.error ? "failed" : ""}` },
      (meta.images || []).map((i) => h("img", { src: `/api/images/${i}`, alt: "Imagen enviada", loading: "lazy" })),
      m.role === "assistant" ? markdown(m.text) : m.text && h("p", {}, m.text),
      (meta.notices || []).map((n) => h("p", { class: "notice" }, n)),
      info && h("footer", {}, info));
  }
  bottom(force) {
    const s = this.scroller;
    if (force || s.scrollHeight - s.scrollTop - s.clientHeight < 200) s.scrollTop = s.scrollHeight;
  }

  async send(text) {
    this.voice.shutUp();
    this.failed = false;
    const body = { text, conversation_id: this.conversation, images: this.images, capabilities: capabilities(), client_key: crypto.randomUUID?.() || String(Math.random()) };
    const run = await api("POST", "/chat", body);
    this.input.value = "";
    this.grow();
    this.thumbs.replaceChildren();
    this.log.append(this.bubble({ role: "user", text, meta: { images: this.images } }));
    this.images = [];
    if (!this.conversation) this.titleEl.textContent = run.title;
    this.conversation = run.conversation_id;
    prefs.set("conversation", this.conversation);
    if (this.run?.id !== run.id) this.follow(run.id);
    this.bottom(true);
  }
  async cancel() { if (this.run) await api("POST", `/runs/${this.run.id}/cancel`); }

  follow(id) {
    this.run = { id, status: "en_marcha" };
    this.steps = h("div", { class: "steps" });
    this.live = h("article", { class: "msg assistant live" });
    this.liveText = "";
    this.log.append(this.steps, this.live);
    const src = this.source = { closed: false };
    const steps = this.steps, live = this.live;
    const show = (a) => {
      const old = steps.querySelector(`[data-action="${a.id}"]`), card = actionCard(a);
      old ? old.replaceWith(card) : steps.append(card);
    };
    const handle = (e) => {
      if (e.type === "snapshot") {
        this.run = e.run;
        this.liveText = e.text;
        steps.replaceChildren();
        e.run.actions.forEach(show);
        live.replaceChildren(e.text ? markdown(e.text) : "");
        if (!["en_marcha", "esperando"].includes(e.run.status)) finish(e.run);
      } else if (e.type === "text") { this.liveText += e.delta; live.replaceChildren(markdown(this.liveText)); }
      else if (e.type === "reset") { this.liveText = ""; live.replaceChildren(); }
      else if (e.type === "progress") steps.append(h("p", { class: "progress" }, e.text));
      else if (e.type === "action") show(e.action);
      else if (e.type === "status") this.run.status = e.status;
      else if (e.type === "done") finish(e.run);
      this.paint();
      this.bottom();
    };
    const finish = (run) => {
      src.closed = true;
      if (this.source !== src) return;
      run.actions.forEach(show);
      this.run = null;
      this.failed = run.status === "fallida";
      run.message ? live.replaceWith(this.bubble(run.message)) : live.remove();
      if (run.status === "cancelada") steps.append(h("p", { class: "progress" }, "Cancelado."));
      this.onchange();
      if (run.message && (prefs.get("speak", false) || this.spoken || this.voice.handsFree)) {
        this.voice.speak(run.message.text).then((ended) => { if (ended && this.voice.handsFree) this.voice.listen(); });
      }
      this.spoken = false;
    };
    this.stream(id, src, handle);
    this.paint();
  }

  async stream(id, src, handle) {
    // Si se corta la conexión, al volver llega una foto completa del estado: no se pierde ni se repite nada.
    let wait = 500;
    while (!src.closed && this.source === src) {
      try {
        const r = await fetch(`/api/runs/${id}/events`);
        if (r.status === 401) { window.dispatchEvent(new Event("booths:unpaired")); return; }
        if (r.status === 404) { src.closed = true; this.run = null; this.paint(); return; }
        const reader = r.body.pipeThrough(new TextDecoderStream()).getReader();
        let buffer = "";
        for (;;) {
          const { value, done } = await reader.read();
          if (done) break;
          if (this.source !== src) { reader.cancel(); return; }
          wait = 500;
          buffer += value;
          const parts = buffer.split("\n\n");
          buffer = parts.pop();
          for (const p of parts) if (p.startsWith("data: ")) handle(JSON.parse(p.slice(6)));
        }
      } catch { /* se reintenta */ }
      if (!src.closed) await new Promise((ok) => setTimeout(ok, wait));
      wait = Math.min(wait * 2, 10000);
    }
  }
}

export function icon(name) {
  const paths = {
    mic: "M12 15a3 3 0 0 0 3-3V6a3 3 0 0 0-6 0v6a3 3 0 0 0 3 3Zm6-3a6 6 0 0 1-12 0M12 18v3", send: "M5 12h14M13 6l6 6-6 6",
    image: "M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4M15 9h.01", chat: "M4 5h16v11H9l-5 4z", missions: "M12 3v4M12 17v4M3 12h4M17 12h4M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6Z",
    projects: "M4 6h7v5H4zM13 13h7v5h-7zM7.5 11v4.500H13", memory: "M12 4a5 5 0 0 0-5 5c-2 1-2 5 0 6a5 5 0 0 0 10 0c2-1 2-5 0-6a5 5 0 0 0-5-5Zm0 0v16",
    library: "M5 4h4v16H5zM9 4h4v16H9zM14 5l4-1 3 15-4 1z", agenda: "M4 6h16v14H4zM4 10h16M8 3v4M16 3v4",
    systems: "M3 12h4l2-6 4 12 3-9 1 3h4", settings: "M4 7h10M18 7h2M4 17h2M10 17h10M14 5v4M6 15v4", more: "M5 12h.01M12 12h.01M19 12h.01",
  };
  const ns = "http://www.w3.org/2000/svg", svg = document.createElementNS(ns, "svg"), p = document.createElementNS(ns, "path");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  p.setAttribute("d", paths[name]);
  svg.append(p);
  return svg;
}
