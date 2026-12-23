import { act, api, h, me, prefs, toast } from "./lib.js";
import { ChatView, icon } from "./chat.js";
import { notify } from "./device.js";
import * as views from "./views.js";

const NAV = [["chat", "Hablar"], ["missions", "Misiones"], ["projects", "Proyectos"], ["memory", "Memoria"], ["library", "Biblioteca"],
  ["agenda", "Agenda"], ["systems", "Sistemas"], ["settings", "Ajustes"]];
const app = document.getElementById("app");
let chat, main, nav, badge, status, current = "chat", timer;
const ctx = { projectId: null, refresh: () => refresh(), openChat: async (id) => { try { await chat.open(id); go("chat"); } catch (e) { toast(e.message, "error"); } },
  testVoice: () => chat.voice.speak("Aquí BOOTHS. Se me oye bien, supongo.") };

function pairing() {
  clearInterval(timer);
  app.className = "pairing";
  const name = /Android/.test(navigator.userAgent) ? "Navegador Android" : /iPhone|iPad/.test(navigator.userAgent) ? "iPhone" : "Navegador";
  app.replaceChildren(h("form", { class: "card", onsubmit: act(async (e) => {
    const f = new FormData(e.currentTarget);
    await api("POST", "/pair", { code: f.get("code"), name: f.get("name"), web: true, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone });
    await start();
  }) }, h("img", { src: "/icon.svg", alt: "", width: 72, height: 72 }), h("h1", {}, "BOOTHS"),
    h("p", {}, "Escribe el código que aparece en la terminal del servidor. Si caducó, ejecuta «booths pair»."),
    h("label", { class: "field" }, h("span", {}, "Código"), h("input", { name: "code", required: true, autocomplete: "one-time-code", autocapitalize: "characters", maxLength: 12 })),
    h("label", { class: "field" }, h("span", {}, "Nombre de este dispositivo"), h("input", { name: "name", required: true, value: name })),
    h("button", { type: "submit", class: "primary" }, "Emparejar")));
}

function go(view) {
  current = view;
  if (view !== "projects") ctx.projectId = null;
  nav.querySelectorAll("button").forEach((b) => b.dataset.view === view ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current"));
  nav.classList.remove("open");
  app.dataset.view = view;
  render();
}

async function render() {
  const view = current;
  if (view === "chat") { main.replaceChildren(chat.root); chat.paint(); chat.bottom(true); return; }
  try {
    const node = await views[view](render, ctx);
    if (view !== current) return;
    const y = main.dataset.view === view ? main.scrollTop : 0;
    main.replaceChildren(node);
    main.dataset.view = view;
    main.scrollTop = y;
  } catch (e) { if (e.status !== 401) main.replaceChildren(h("div", { class: "page" }, h("p", { class: "notice" }, e.message), h("button", { onclick: render }, "Reintentar"))); }
}

async function refresh() {
  try {
    const s = await api("GET", "/status");
    const waiting = s.approvals + s.pending_memories;
    badge.textContent = s.approvals || "";
    badge.hidden = !s.approvals;
    status.textContent = s.limited ? "Modo limitado, sin IA" : { gemini: "Gemini", anthropic: "Claude" }[s.provider] || "Modelo alternativo";
    status.className = `status ${s.limited ? "warn" : "ok"}`;
    status.title = `Hoy: $${s.spent_today.toFixed(4)} de $${s.daily_budget}`;
    navigator.setAppBadge?.(waiting).catch(() => {});
    // Cada dispositivo lleva su propia cuenta: verlo aquí no se lo quita al teléfono.
    const seen = prefs.get("seen", null);
    if (seen === null || seen > s.last_notification) prefs.set("seen", s.last_notification);
    else if (s.last_notification > seen) {
      const fresh = (await api("GET", `/notifications?after=${seen}&unread=false`)).sort((a, b) => a.id - b.id);
      prefs.set("seen", s.last_notification);
      for (const n of fresh) await notify(n.title, n.body);
    }
  } catch (e) { if (status && e.status !== 401) { status.textContent = "Sin conexión con el servidor"; status.className = "status bad"; } }
}

async function start() {
  try { Object.assign(me, await api("GET", "/me")); } catch (e) {
    if (e.status !== 401) app.replaceChildren(h("div", { class: "page" }, h("p", { class: "notice" }, e.message), h("button", { onclick: start }, "Reintentar")));
    return;
  }
  app.className = "shell";
  badge = h("span", { class: "badge", hidden: true });
  status = h("p", { class: "status" });
  chat = new ChatView({ onchange: refresh });
  main = h("main", {});
  nav = h("nav", { "aria-label": "Secciones" }, h("div", { class: "brand" }, h("img", { src: "/icon.svg", alt: "", width: 32, height: 32 }), "BOOTHS"),
    NAV.map(([id, label]) => h("button", { "data-view": id, onclick: () => go(id) }, icon(id), h("span", {}, label), id === "missions" && badge)),
    h("button", { class: "more", "aria-label": "Más secciones", onclick: () => nav.classList.toggle("open") }, icon("more"), h("span", {}, "Más")), status);
  app.replaceChildren(nav, main);
  const last = prefs.get("conversation", null);
  if (last) await chat.open(last).catch(() => chat.fresh());
  go("chat");
  refresh();
  clearInterval(timer);
  timer = setInterval(() => { if (!document.hidden) refresh(); }, 15000);
}

window.addEventListener("booths:unpaired", pairing);
document.addEventListener("visibilitychange", () => { if (!document.hidden && nav?.isConnected) refresh(); });
navigator.serviceWorker?.register("/sw.js").catch(() => {});
start();
