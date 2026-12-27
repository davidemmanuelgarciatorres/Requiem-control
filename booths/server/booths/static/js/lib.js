// Utilidades: DOM sin innerHTML (nada de lo que llegue del servidor se interpreta como HTML), API y avisos.
export function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (k in el && k !== "list" && k !== "form") el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...children.flat(Infinity).filter((c) => c != null && c !== false));
  return el;
}

export class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

export async function api(method, path, body) {
  const headers = { "X-Booths": "1" };
  let payload;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) { headers["Content-Type"] = "application/json"; payload = JSON.stringify(body); }
  let r;
  try { r = await fetch("/api" + path, { method, headers, body: payload }); }
  catch { throw new ApiError(0, "No llego al servidor de BOOTHS."); }
  const data = r.headers.get("content-type")?.includes("json") ? await r.json() : await r.text();
  if (!r.ok) {
    if (r.status === 401) window.dispatchEvent(new Event("booths:unpaired"));
    throw new ApiError(r.status, data?.detail || `Error ${r.status}`);
  }
  return data;
}

export const me = { id: null };  // sesión de este navegador

export function toast(text, kind = "info") {
  const t = h("div", { class: `toast ${kind}` }, text);
  document.getElementById("toasts").append(t);
  setTimeout(() => t.remove(), 6000);
}

// Envuelve acciones de botones: evita dobles pulsaciones y cuenta el error.
export const act = (fn) => async (e) => {
  e?.preventDefault?.();
  const el = e?.currentTarget;
  const button = el?.tagName === "FORM" ? el.querySelector("[type=submit]") : el;
  if (button?.disabled) return;
  if (button) button.disabled = true;
  try { await fn(e); } catch (err) { toast(err.message, "error"); }
  finally { if (button) button.disabled = false; }
};

export const when = (iso) => iso
  ? new Date(iso).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "";
export const money = (n) => n === 0 ? "$0" : n < 0.01 ? `$${n.toFixed(5)}` : `$${n.toFixed(2)}`;

export const prefs = {
  get(k, d) { try { return JSON.parse(localStorage.getItem("booths." + k)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem("booths." + k, JSON.stringify(v)); } catch { /* navegación privada */ } },
};

export function confirmBox(title, text, ok = "Borrar") {
  return new Promise((resolve) => {
    const d = h("dialog", { class: "box", onclose: () => { resolve(d.returnValue === "ok"); d.remove(); } },
      h("form", { method: "dialog" }, h("h2", {}, title), h("p", {}, text),
        h("div", { class: "row end" },
          h("button", { value: "no", class: "ghost" }, "Cancelar"),
          h("button", { value: "ok", class: "danger" }, ok))));
    document.body.append(d);
    d.showModal();
  });
}

// Markdown mínimo y seguro: párrafos, listas, títulos, código, negrita, cursiva y enlaces http(s).
function inline(text) {
  const out = [];
  const re = /`([^`]+)`|\*\*([^*]+)\*\*|\*([^*\n]+)\*|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)|(https?:\/\/[^\s<>()]+[^\s<>().,;:])/g;
  let last = 0;
  for (const m of text.matchAll(re)) {
    out.push(text.slice(last, m.index));
    if (m[1]) out.push(h("code", {}, m[1]));
    else if (m[2]) out.push(h("strong", {}, m[2]));
    else if (m[3]) out.push(h("em", {}, m[3]));
    else out.push(h("a", { href: m[5] || m[6], target: "_blank", rel: "noopener noreferrer" }, m[4] || m[6]));
    last = m.index + m[0].length;
  }
  return [...out, text.slice(last)];
}

export function markdown(text) {
  const root = h("div", { class: "md" });
  text.split(/```/).forEach((part, i) => {
    if (i % 2) { root.append(h("pre", {}, h("code", {}, part.replace(/^\w*\n/, "")))); return; }
    let list = null;
    for (const line of part.split("\n")) {
      const item = line.match(/^\s*(?:([-*•])|(\d+)[.)])\s+(.*)/);
      if (item) {
        const tag = item[1] ? "UL" : "OL";
        if (list?.tagName !== tag) root.append(list = h(tag.toLowerCase(), item[2] ? { start: +item[2] } : {}));
        list.append(h("li", {}, inline(item[3])));
        continue;
      }
      if (!line.trim()) { list = null; continue; }
      if (list && /^\s{2,}/.test(line)) { list.lastChild.append(h("br"), ...inline(line.trim())); continue; }
      list = null;
      const title = line.match(/^#{1,4}\s+(.*)/);
      root.append(title ? h("h3", {}, inline(title[1])) : h("p", {}, inline(line)));
    }
  });
  return root;
}
