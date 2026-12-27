// Panel web del dispositivo: configuración, monitor de conexión y pruebas de hardware.
// Todo pide el PIN que solo se ve en la pantalla. Las pruebas de cámara y micrófono abren el mismo permiso con botón:
// nadie puede capturar a distancia.
#include "app.h"

#ifndef EU_QEMU
#include <ArduinoJson.h>
#include <WebServer.h>

#include "panel_html.h"

namespace {
WebServer server(80);
uint32_t restart_at = 0;

void secure() {
  server.sendHeader("Cache-Control", "no-store");
  server.sendHeader("X-Content-Type-Options", "nosniff");
  server.sendHeader("X-Frame-Options", "DENY");
}

void reply(int code, const JsonDocument &d) {
  String out;
  serializeJson(d, out);
  secure();
  server.send(code, "application/json", out);
}

void fail(int code, const char *message) {
  JsonDocument d;
  d["error"] = message;
  reply(code, d);
}

// Exigir una cabecera propia impide además que otra página web haga estas peticiones a escondidas (CSRF).
bool authorized() {
  if (net::pin_ok(server.header("X-Eurelio-Pin"))) return true;
  fail(401, "PIN incorrecto. Tras 5 intentos hay que esperar un minuto.");
  return false;
}

void status() {
  if (!authorized()) return;
  JsonDocument d;
  d["firmware"] = FW_VERSION;
  d["setup_mode"] = net::setup_mode();
  d["online"] = net::online();
  d["ip"] = net::ip();
  d["rssi"] = net::rssi();
  d["latency_ms"] = net::latency_ms();
  d["error"] = net::last_error();
  d["display"] = display::present();
  d["camera"] = sensors::camera_name();
  d["screen"] = eu_screen();
  d["heap"] = ESP.getFreeHeap();
  d["psram"] = ESP.getFreePsram();
  d["uptime_s"] = millis() / 1000;
  d["result"] = local_result_available() ? (capture.kind == EU_KIND_PHOTO ? "photo" : "audio") : "";
  JsonObject c = d["config"].to<JsonObject>();
  c["ssid"] = settings.ssid;
  c["bridge"] = settings.bridge;
  c["has_password"] = !settings.password.isEmpty();  // las claves nunca se devuelven
  c["has_token"] = !settings.token.isEmpty();
  c["mirror_h"] = settings.mirror_h;
  c["mirror_v"] = settings.mirror_v;
  c["contrast"] = settings.contrast;
  reply(200, d);
}

void config() {
  if (!authorized()) return;
  JsonDocument d;
  if (deserializeJson(d, server.arg("plain"))) return fail(400, "JSON inválido");
  Settings n = settings;
  if (d["ssid"].is<const char *>()) n.ssid = d["ssid"].as<String>();
  if (d["password"].is<const char *>()) n.password = d["password"].as<String>();
  if (d["bridge"].is<const char *>()) n.bridge = d["bridge"].as<String>();
  if (d["token"].is<const char *>()) n.token = d["token"].as<String>();
  if (d["mirror_h"].is<bool>()) n.mirror_h = d["mirror_h"];
  if (d["mirror_v"].is<bool>()) n.mirror_v = d["mirror_v"];
  if (d["contrast"].is<int>()) n.contrast = constrain(d["contrast"].as<int>(), 0, 255);
  n.bridge.trim();
  while (n.bridge.endsWith("/")) n.bridge.remove(n.bridge.length() - 1);
  if (n.ssid.length() > 32 || n.password.length() > 63 || n.token.length() > 128 || n.bridge.length() > 128) return fail(400, "Un campo es demasiado largo");
  if (n.password.length() && n.password.length() < 8) return fail(400, "La clave del Wi-Fi tiene al menos 8 caracteres");
  if (n.bridge.length() && !n.bridge.startsWith("http://") && !n.bridge.startsWith("https://")) return fail(400, "La dirección del puente empieza con http:// o https://");
  // La red y el puente se aplican al reiniciar: otra tarea está usando esos textos. La pantalla cambia al momento.
  bool reconnect = n.ssid != settings.ssid || n.password != settings.password || n.bridge != settings.bridge || n.token != settings.token;
  settings_save(n);
  settings.mirror_h = n.mirror_h;
  settings.mirror_v = n.mirror_v;
  settings.contrast = n.contrast;
  eu_set_mirror(n.mirror_h, n.mirror_v);
  display::contrast(n.contrast);
  JsonDocument r;
  r["ok"] = true;
  r["restart"] = reconnect;
  reply(200, r);
  if (reconnect) restart_at = millis() + 800;
}

void test() {
  if (!authorized()) return;
  JsonDocument d;
  if (deserializeJson(d, server.arg("plain"))) return fail(400, "JSON inválido");
  String what = d["what"] | "";
  if (what == "display") post_event(EU_EV_TEST_DISPLAY);
  else if (what == "camera") post_event(EU_EV_TEST_PHOTO);
  else if (what == "mic") post_event(EU_EV_TEST_AUDIO);
  else return fail(400, "Prueba desconocida");
  JsonDocument r;
  r["ok"] = true;
  reply(202, r);
}

void result() {
  if (!authorized()) return;
  if (!local_result_available()) return fail(404, "No hay una captura de prueba");
  secure();
  if (capture.kind == EU_KIND_AUDIO) {
    server.sendHeader("X-Eurelio-Dbfs", String(eu_dbfs(reinterpret_cast<int16_t *>(capture.data + WAV_HEADER), (capture.size - WAV_HEADER) / 2)));
  }
  server.send_P(200, capture.kind == EU_KIND_PHOTO ? "image/jpeg" : "audio/wav", reinterpret_cast<const char *>(capture.data), capture.size);
  local_result_done();  // se entrega una sola vez y se borra
}
}  // namespace

namespace panel {
void begin() {
  static const char *headers[] = {"X-Eurelio-Pin"};
  server.collectHeaders(headers, 1);
  server.on("/", HTTP_GET, [] {
    secure();
    server.sendHeader("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; img-src blob:; media-src blob:");
    server.send_P(200, "text/html; charset=utf-8", PANEL_HTML);
  });
  server.on("/api/status", HTTP_GET, status);
  server.on("/api/config", HTTP_POST, config);
  server.on("/api/test", HTTP_POST, test);
  server.on("/api/test/result", HTTP_GET, result);
  server.onNotFound([] { fail(404, "No existe"); });
  server.begin();
}
void loop() {
  server.handleClient();
  if (restart_at && (int32_t)(millis() - restart_at) >= 0) ESP.restart();
}
}  // namespace panel
#else
namespace panel {
void begin() {}
void loop() {}
}  // namespace panel
#endif
