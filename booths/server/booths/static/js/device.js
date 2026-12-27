// Lo que este navegador puede hacer de verdad. Solo se anuncia al servidor lo que está disponible.
import { api, h, me, toast } from "./lib.js";

let audio;
function chime() {
  try {
    audio ||= new AudioContext();
    [0, 0.3, 0.6].forEach((d) => {
      const o = audio.createOscillator(), g = audio.createGain(), t = audio.currentTime + d;
      o.frequency.value = 880;
      g.gain.setValueAtTime(0.25, t);
      g.gain.exponentialRampToValueAtTime(0.001, t + 0.25);
      o.connect(g).connect(audio.destination);
      o.start(t); o.stop(t + 0.26);
    });
  } catch { /* sin audio: queda el aviso visual */ }
}

export async function notify(title, body) {
  toast(body ? `${title} — ${body}` : title);
  if ("Notification" in window && Notification.permission === "granted") {
    const reg = await navigator.serviceWorker?.getRegistration();
    if (reg) await reg.showNotification(title, { body, icon: "/icon-192.png" });
    else new Notification(title, { body, icon: "/icon-192.png" });
  }
}

const map = (a) => a.navigate
  ? `https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(a.query)}`
  : `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(a.query)}`;

// auto: se ejecuta solo. tap: el navegador exige que lo pulses tú.
const TOOLS = {
  device_timer: { auto: true, run: async (a) => {
    setTimeout(() => { chime(); notify(a.label || "Temporizador", "Se acabó el tiempo."); }, a.seconds * 1000);
    return "Temporizador en marcha en esta página; si se cierra, se pierde.";
  } },
  device_notify: { auto: true, run: async (a) => { await notify(a.title, a.body); return "Aviso mostrado."; } },
  device_map: { label: "Abrir mapa", run: async (a) => open(map(a), "Mapa abierto.") },
  device_open_url: { label: "Abrir enlace", run: async (a) => open(a.url, "Enlace abierto.") },
  ...(navigator.share ? { device_share: { label: "Compartir", run: async (a) => { await navigator.share({ text: a.text }); return "Compartido."; } } } : {}),
};
async function open(url, done) {
  if (!window.open(url, "_blank", "noopener")) { /* con noopener siempre devuelve null */ }
  return done;
}

export const capabilities = () => Object.keys(TOOLS);

const running = new Set();
export async function execute(action) {
  if (running.has(action.id)) return;
  running.add(action.id);
  let ok = true, detail;
  try { detail = await TOOLS[action.tool].run(action.input); } catch (e) { ok = false; detail = e.message || "No se pudo."; }
  try { await api("POST", `/actions/${action.id}/result`, { ok, detail }); }
  catch (e) { running.delete(action.id); toast(e.message, "error"); }
}

export function deviceControl(action) {
  const t = TOOLS[action.tool];
  if (!t || (action.device && action.device !== me.id)) return h("p", { class: "muted" }, "Esto lo tiene que hacer el dispositivo donde lo pediste.");
  if (t.auto) { execute(action); return h("p", { class: "muted" }, "Ejecutando en este dispositivo…"); }
  return h("button", { class: "primary", onclick: () => execute(action) }, t.label);
}
