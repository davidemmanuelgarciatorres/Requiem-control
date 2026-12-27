// Piezas compartidas del firmware.
#pragma once
#include <Arduino.h>

#include <atomic>

#include "eu_core.h"

constexpr char FW_VERSION[] = "1.0.0";
constexpr uint32_t SAMPLE_RATE = 16000;
constexpr size_t WAV_HEADER = 44;

struct Settings {
  String ssid, password, bridge, token;
  bool mirror_h = false, mirror_v = false;
  uint8_t contrast = 0xCF;
};

// Una captura vive solo en memoria. wipe() la sobrescribe con ceros antes de liberarla.
struct Capture {
  uint8_t *data = nullptr;
  size_t size = 0, capacity = 0;
  int kind = EU_KIND_NONE;
  void wipe();
  bool reserve(size_t bytes);
};

extern Settings settings;
extern Capture capture;
extern std::atomic<bool> capture_allowed;  // copia de eu_capture_allowed() para las tareas de captura
extern std::atomic<bool> stop_audio;

void settings_load();
void settings_save(const Settings &settings);
void settings_clear();

namespace display {
bool begin();
void show(const uint8_t *panel_buffer);
void contrast(uint8_t value);
bool present();
}  // namespace display

namespace sensors {
bool record_audio();  // bloquea hasta terminar; se corta en cuanto capture_allowed pasa a falso
bool take_photo();
const char *camera_name();
}  // namespace sensors

namespace net {
struct Reply {
  bool ok = false, demo = true;
  String kind, name, text;  // kind: "answer" o "command"
  int http = 0;
};
void begin();
void loop();          // en su propia tarea
bool online();        // Wi-Fi conectado y puente respondiendo
bool setup_mode();    // punto de acceso propio para configurar
String notice();      // lo que se muestra en la pantalla para entrar al panel
Reply send_capture();
int rssi();
String ip();
String pin();
String last_error();
uint32_t latency_ms();
bool pin_ok(const String &candidate);
}  // namespace net

namespace panel {
void begin();
void loop();
}  // namespace panel

void post_event(int event);  // desde cualquier tarea; se atiende en loop()
bool local_result_available();
void local_result_done();
