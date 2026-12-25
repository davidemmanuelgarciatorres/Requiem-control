// Prueba la web en un navegador real contra un servidor real, sin IA (modo limitado). Uso: node webtest/web.test.js
const { chromium } = require("playwright");
const { spawn, execFileSync } = require("child_process");
const assert = require("node:assert/strict");
const fs = require("fs"), os = require("os"), path = require("path");

const PY = process.env.PYTHON || "python", PORT = process.env.PORT || "8798", SHOTS = process.env.SHOTS;
const data = fs.mkdtempSync(path.join(os.tmpdir(), "booths-web-")), base = `http://127.0.0.1:${PORT}`;
const env = { ...process.env, BOOTHS_DATA_DIR: data, BOOTHS_PORT: PORT, ANTHROPIC_API_KEY: "" };
const server = spawn(PY, ["-m", "booths.cli", "serve"], { env, stdio: "ignore" });

(async () => {
  for (let i = 0; ; i++) {
    try { if ((await fetch(base + "/api/health")).ok) break; } catch { /* arrancando */ }
    assert(i < 100, "el servidor no arrancó");
    await new Promise((r) => setTimeout(r, 200));
  }
  const browser = await chromium.launch(), errors = [];
  const device = async (viewport, name) => {
    const c = await browser.newContext({ viewport, isMobile: viewport.width < 500, hasTouch: viewport.width < 500, locale: "es-MX", timezoneId: "America/Mexico_City" });
    const p = await c.newPage();
    p.on("pageerror", (e) => errors.push(`${name}: ${e.message}`));
    p.on("console", (m) => { if (m.type() === "error" && !m.text().includes("401")) errors.push(`${name}: ${m.text()}`); });
    const code = execFileSync(PY, ["-m", "booths.cli", "pair"], { env }).toString().match(/: ([A-Z0-9-]+)/)[1];
    await p.goto(base);
    await p.fill("[name=code]", code);
    await p.click("[type=submit]");
    await p.waitForSelector(".chat");
    return p;
  };
  const say = async (p, text) => {
    const done = p.locator(".msg.assistant:not(.live)"), n = await done.count();
    await p.fill("textarea", text);
    await p.click(".send");
    await done.nth(n).waitFor({ timeout: 10000 });
    return done.nth(n).innerText();
  };
  const shot = (p, n) => SHOTS && p.screenshot({ path: path.join(SHOTS, n + ".png") });

  const phone = await device({ width: 390, height: 800 }, "móvil");
  await shot(phone, "m-home");
  assert.match(await say(phone, "¿Cuánto es (19*23)+4?"), /441/);
  await say(phone, "Recuerda que prefiero reuniones por la tarde");
  await say(phone, "temporizador de 1 segundo");
  assert.equal(await phone.getByText("Ejecutando en este dispositivo").count(), 0, "la tarjeta se quedó en «Ejecutando»");
  await phone.locator(".toast", { hasText: "Se acabó el tiempo" }).waitFor({ timeout: 5000 });
  await shot(phone, "m-chat");

  const desk = await device({ width: 1280, height: 820 }, "escritorio");
  await desk.evaluate(async () => {
    const post = (p, b) => fetch("/api" + p, { method: "POST", headers: { "X-Booths": "1", "Content-Type": "application/json" }, body: JSON.stringify(b) }).then((r) => r.json());
    const p = await post("/projects", { title: "Brazo robótico <img src=x onerror=alert(1)>", goal: "Un brazo de 4 ejes" });
    const t = await post("/tasks", { title: "Elegir servos", project_id: p.id, priority: 1 });
    await post("/tasks", { title: "Imprimir la base", project_id: p.id, depends_on: [t.id] });
  });
  for (const [view, text] of [["missions", "Misiones"], ["projects", "Brazo robótico <img"], ["memory", "reuniones por la tarde"], ["library", "Biblioteca"], ["agenda", "Agenda"], ["systems", "Base de datos"], ["settings", "Tope diario"]]) {
    await desk.click(`nav [data-view=${view}]`);
    await desk.locator("main", { hasText: text }).waitFor({ timeout: 45000 });
    if (view === "projects") { await desk.click(".project"); await desk.getByText("Obstáculos").waitFor(); }
    await shot(desk, "d-" + view);
  }
  await desk.selectOption("[name=provider_order]", "compatible,gemini,anthropic");
  await desk.locator("form", { has: desk.locator("[name=provider_order]") }).getByRole("button", { name: "Guardar" }).click();
  await desk.locator(".toast", { hasText: "Guardado." }).waitFor();
  await desk.reload();
  assert.deepEqual(await desk.evaluate(() => fetch("/api/settings").then((r) => r.json()).then((s) => s.provider_order)), ["compatible", "gemini", "anthropic"]);
  for (const p of [phone, desk]) assert.equal(await p.evaluate(() => document.documentElement.scrollWidth - innerWidth), 0, "se desborda a lo ancho");

  // Al recargar vuelve la conversación guardada.
  await phone.reload();
  await phone.locator(".msg", { hasText: "441" }).waitFor();
  assert.deepEqual(errors, []);
  await browser.close();
  console.log("Web: todo correcto");
})().catch((e) => { console.error(e); process.exitCode = 1; }).finally(() => {
  server.once("exit", () => { fs.rmSync(data, { recursive: true, force: true }); process.exit(); });
  server.kill();
});
