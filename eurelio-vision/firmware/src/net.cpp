// Wi-Fi, modo de configuración y conversación con el puente.
#include "app.h"

#include <ArduinoJson.h>
#include <Preferences.h>
#include <esp_random.h>

#ifndef EU_QEMU
#include <WiFi.h>
#include <esp_crt_bundle.h>
#include <esp_http_client.h>
#endif

namespace {
Preferences store;
// net::loop() corre en su propia tarea para que un puente caído no congele botones ni pantalla. Lo que se comparte con
// las demás tareas es atómico; los textos de abajo se escriben una vez en begin().
String pin_code, ap_name, ap_password;
std::atomic<const char *> error_text{""};
std::atomic<bool> ap_mode{false}, bridge_ok{false};
std::atomic<uint32_t> latency{0};
uint32_t next_hello = 0, lost_since = 0;
int pin_failures = 0;
uint32_t pin_locked_until = 0;

String random_digits(int n) {
  String s;
  while ((int)s.length() < n) s += (char)('0' + esp_random() % 10);
  return s;
}

#ifndef EU_QEMU
constexpr size_t MAX_REPLY = 4096;

struct Body {
  String text;
  bool overflow = false;
};

esp_err_t on_http(esp_http_client_event_t *e) {
  if (e->event_id == HTTP_EVENT_ON_DATA) {
    auto *b = static_cast<Body *>(e->user_data);
    if (b->text.length() + e->data_len > MAX_REPLY) b->overflow = true;
    else b->text.concat(static_cast<const char *>(e->data), e->data_len);
  }
  return ESP_OK;
}

int request(const char *path, const char *type, const uint8_t *data, size_t size, bool consent, Body &body, int timeout) {
  String url = settings.bridge + path;
  esp_http_client_config_t c = {};
  c.url = url.c_str();
  c.method = HTTP_METHOD_POST;
  c.timeout_ms = timeout;
  c.event_handler = on_http;
  c.user_data = &body;
  c.crt_bundle_attach = esp_crt_bundle_attach;  // con https:// se verifica el certificado
  c.disable_auto_redirect = true;               // el token no debe viajar a otro servidor
  esp_http_client_handle_t h = esp_http_client_init(&c);
  if (!h) return -1;
  String auth = "Bearer " + settings.token;
  esp_http_client_set_header(h, "Authorization", auth.c_str());
  esp_http_client_set_header(h, "Content-Type", type);
  esp_http_client_set_header(h, "X-Eurelio-Device", ap_name.c_str());
  if (consent) esp_http_client_set_header(h, "X-Eurelio-Consent", "boton-a");
  esp_http_client_set_post_field(h, reinterpret_cast<const char *>(data), size);
  esp_err_t err = esp_http_client_perform(h);
  int status = err == ESP_OK ? esp_http_client_get_status_code(h) : -1;
  if (err != ESP_OK) error_text = esp_err_to_name(err);
  esp_http_client_cleanup(h);
  return body.overflow ? -2 : status;
}

void hello() {
  JsonDocument d;
  d["firmware"] = FW_VERSION;
  d["rssi"] = WiFi.RSSI();
  d["heap"] = ESP.getFreeHeap();
  d["psram"] = ESP.getFreePsram();
  d["uptime_s"] = millis() / 1000;
  d["camera"] = sensors::camera_name();
  String out;
  serializeJson(d, out);
  Body body;
  uint32_t t = millis();
  int status = request("/v1/hello", "application/json", reinterpret_cast<const uint8_t *>(out.c_str()), out.length(), false, body, 3000);
  bool now_ok = status == 200;
  if (now_ok) { latency = millis() - t; error_text = ""; }
  else if (status == 401) error_text = "El puente rechazó el token";
  else if (status > 0) error_text = "El puente respondió con un error";
  if (now_ok != bridge_ok) {
    bridge_ok = now_ok;
    post_event(now_ok ? EU_EV_LINK_UP : EU_EV_LINK_DOWN);
  }
}

void start_ap() {
  ap_mode = true;
  WiFi.mode(WIFI_AP);
  WiFi.softAP(ap_name.c_str(), ap_password.c_str());
}
#endif
}  // namespace

void settings_load() {
  store.begin("eurelio", false);
  settings.ssid = store.getString("ssid", "");
  settings.password = store.getString("pass", "");
  settings.bridge = store.getString("bridge", "");
  settings.token = store.getString("token", "");
  settings.mirror_h = store.getBool("mh", false);
  settings.mirror_v = store.getBool("mv", false);
  settings.contrast = store.getUChar("contrast", 0xCF);
}

void settings_save(const Settings &settings) {
  store.putString("ssid", settings.ssid);
  store.putString("pass", settings.password);
  store.putString("bridge", settings.bridge);
  store.putString("token", settings.token);
  store.putBool("mh", settings.mirror_h);
  store.putBool("mv", settings.mirror_v);
  store.putUChar("contrast", settings.contrast);
}

void settings_clear() { store.clear(); }

namespace net {

void begin() {
  uint64_t mac = ESP.getEfuseMac();
  char id[8];
  snprintf(id, sizeof(id), "EV-%02X%02X", (unsigned)(mac >> 32) & 0xFF, (unsigned)(mac >> 40) & 0xFF);
  ap_name = id;
  pin_code = random_digits(6);
  ap_password = random_digits(8);
#ifdef EU_QEMU
  bridge_ok = true;
  post_event(EU_EV_LINK_UP);
#else
  if (settings.ssid.isEmpty()) return start_ap();
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(settings.ssid.c_str(), settings.password.c_str());
#endif
}

void loop() {
#ifndef EU_QEMU
  if (ap_mode) return;
  uint32_t now = millis();
  if (WiFi.status() != WL_CONNECTED) {
    if (!lost_since) lost_since = now ? now : 1;
    if (bridge_ok) { bridge_ok = false; post_event(EU_EV_LINK_DOWN); }
    error_text = "Sin conexión a la red Wi-Fi";
    if (now - lost_since > 60000 && now < 120000) start_ap();  // red mal escrita: vuelve a configurar
    return;
  }
  lost_since = 0;
  if (settings.bridge.isEmpty()) { error_text = "Falta la dirección del puente"; return; }
  if ((int32_t)(now - next_hello) >= 0) {
    hello();
    next_hello = millis() + (bridge_ok ? 10000 : 5000);
  }
#endif
}

bool online() { return bridge_ok; }
bool setup_mode() { return ap_mode; }

String notice() {
  if (ap_mode) return "Red Wi-Fi\n" + ap_name + "\nClave:\n" + ap_password;
  return "Panel:\n" + ip() + "\nPIN " + pin_code;
}

Reply send_capture() {
  Reply r;
#ifdef EU_QEMU
  delay(200);
  r.ok = true;
  r.kind = "answer";
  r.text = capture.kind == EU_KIND_PHOTO ? "Foto ficticia recibida." : "Respuesta ficticia del emulador.";
#else
  Body body;
  bool photo = capture.kind == EU_KIND_PHOTO;
  r.http = request(photo ? "/v1/ask/image" : "/v1/ask/audio", photo ? "image/jpeg" : "audio/wav", capture.data, capture.size, true, body, EU_SEND_TIMEOUT_MS - 2000);
  JsonDocument d;
  if (r.http != 200 || deserializeJson(d, body.text)) return r;
  r.kind = d["kind"] | "";
  r.name = d["name"] | "";
  r.text = d["text"] | "";
  r.demo = d["demo"] | true;
  r.ok = r.kind == "answer" || r.kind == "command";
#endif
  return r;
}

int rssi() {
#ifdef EU_QEMU
  return 0;
#else
  return ap_mode ? 0 : WiFi.RSSI();
#endif
}

String ip() {
#ifdef EU_QEMU
  return "0.0.0.0";
#else
  return ap_mode ? WiFi.softAPIP().toString() : WiFi.localIP().toString();
#endif
}

String pin() { return pin_code; }
String last_error() { return error_text.load(); }
uint32_t latency_ms() { return latency; }

bool pin_ok(const String &candidate) {
  uint32_t now = millis();
  if (pin_failures >= 5) {
    if ((int32_t)(now - pin_locked_until) < 0) return false;
    pin_failures = 0;
  }
  uint8_t diff = candidate.length() == pin_code.length() ? 0 : 1;
  for (size_t i = 0; i < pin_code.length(); i++) diff |= (uint8_t)(candidate[i % (candidate.length() + 1)] ^ pin_code[i]);
  if (!diff) { pin_failures = 0; return true; }
  if (++pin_failures >= 5) pin_locked_until = now + 60000;
  return false;
}

}  // namespace net
