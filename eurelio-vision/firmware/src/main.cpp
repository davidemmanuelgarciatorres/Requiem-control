// EURELIO VISION · firmware de demostración para XIAO ESP32-S3 Sense
//
// Prototipo educativo. No es un dispositivo médico: no diagnostica, no receta y no debe usarse con pacientes.
//
// loop() mueve el núcleo (core/eu_core.cpp), los botones, la pantalla y el panel. Una tarea aparte hace lo que bloquea:
// grabar, fotografiar y enviar; y otra vigila la red. Se hablan solo por colas y atómicos.
#include "app.h"
#include "pins.h"

Settings settings;
Capture capture;
std::atomic<bool> capture_allowed{false}, stop_audio{false};

namespace {
struct Answer {
  char text[EU_TEXT_MAX + 1];
  bool demo;
};

QueueHandle_t events, jobs, answers;
std::atomic<bool> busy{false}, discard{false}, local_ready{false};
eu_button_t button_a = {}, button_b = {};
uint32_t b_pressed = 0, local_since = 0;
constexpr uint32_t LOCAL_RESULT_MS = 60000;  // una captura de prueba que nadie recoge se borra sola
String line;

int command_event(const String &name) {
  if (name == "photo") return EU_EV_REQ_PHOTO;
  if (name == "ask") return EU_EV_REQ_AUDIO;
  if (name == "next") return EU_EV_NEXT;
  if (name == "repeat") return EU_EV_REPEAT;
  return EU_EV_CLOSE;
}

void worker(void *) {
  int job;
  for (;;) {
    if (xQueueReceive(jobs, &job, portMAX_DELAY) != pdTRUE) continue;
    if (job == EU_ACT_START_AUDIO || job == EU_ACT_TAKE_PHOTO) {
      bool ok = job == EU_ACT_START_AUDIO ? sensors::record_audio() : sensors::take_photo();
      if (discard) capture.wipe();
      else post_event(ok ? EU_EV_CAPTURED : EU_EV_CAPTURE_FAIL);
    } else if (job == EU_ACT_SEND) {
      net::Reply r = discard ? net::Reply{} : net::send_capture();
      capture.wipe();  // enviada o no, la captura deja de existir aquí
      if (!discard) {
        if (!r.ok) post_event(EU_EV_SEND_FAIL);
        else if (r.kind == "command") post_event(command_event(r.name));
        else {
          Answer a;
          strlcpy(a.text, r.text.c_str(), sizeof(a.text));
          a.demo = r.demo;
          xQueueSend(answers, &a, 0);
        }
      }
    }
    busy = uxQueueMessagesWaiting(jobs) > 0;
  }
}

void led(bool on) {
#ifndef EU_QEMU
  digitalWrite(PIN_LED, on ? HIGH : LOW);
#else
  (void)on;
#endif
}

void local_result_ready() {
  local_since = millis();
  local_ready = true;
}

void run_actions() {
  for (int a; (a = eu_next_action()) != EU_ACT_NONE;) {
    switch (a) {
      case EU_ACT_START_AUDIO:
      case EU_ACT_TAKE_PHOTO:
        if (busy) { eu_event(EU_EV_CAPTURE_FAIL, millis()); break; }  // la captura anterior aún se está borrando
        local_result_done();
        discard = false;
        stop_audio = false;
        capture_allowed = eu_capture_allowed() != 0;
        led(true);  // primero el aviso, luego la captura
        [[fallthrough]];
      case EU_ACT_SEND:
        busy = true;
        xQueueSend(jobs, &a, portMAX_DELAY);
        break;
      case EU_ACT_STOP_AUDIO: stop_audio = true; break;
      case EU_ACT_KEEP_LOCAL: local_result_ready(); break;
      case EU_ACT_DISCARD:
        discard = true;
        stop_audio = true;
        if (!busy) capture.wipe();
        break;
    }
  }
}

void print_status() {
  static const char *names[] = {"arranque", "espera", "permiso", "captura", "enviando", "respuesta", "privado", "aviso", "prueba", "config"};
  Serial.printf("estado pantalla=%s led=%d permitido=%d enlace=%d heap=%u psram=%u oled=%d\n", names[eu_screen()], eu_led(),
                eu_capture_allowed(), net::online(), (unsigned)ESP.getFreeHeap(), (unsigned)ESP.getFreePsram(), display::present());
}

void print_screen() {
  const uint8_t *fb = eu_framebuffer();
  Serial.println("pantalla");
  for (int y = 0; y < EU_HEIGHT; y++) {
    char row[EU_WIDTH + 1];
    for (int x = 0; x < EU_WIDTH; x++) row[x] = fb[(y >> 3) * EU_WIDTH + x] >> (y & 7) & 1 ? '#' : '.';
    row[EU_WIDTH] = 0;
    Serial.println(row);
  }
}

void serial_command(const String &c) {
#ifdef EU_QEMU
  Serial.printf("recibido %s\n", c.c_str());  // acuse: el puerto serie emulado pierde caracteres a veces
#endif
  if (c == "estado") print_status();
  else if (c == "pantalla") print_screen();
  else if (c == "prueba") eu_event(EU_EV_TEST_DISPLAY, millis());
  else if (c == "panel") eu_notice(net::notice().c_str(), millis());
  else if (c == "borrar") { settings_clear(); Serial.println("ajustes borrados"); delay(100); ESP.restart(); }
#ifdef EU_QEMU
  // Solo en el emulador se puede "pulsar" por el puerto serie. En la placa real el permiso exige un dedo.
  else if (c == "a") eu_event(EU_EV_A, millis());
  else if (c == "b") eu_event(EU_EV_B, millis());
  else if (c == "privado 1") eu_event(EU_EV_PRIVACY_ON, millis());
  else if (c == "privado 0") eu_event(EU_EV_PRIVACY_OFF, millis());
#endif
  else Serial.println("comandos: estado, pantalla, prueba, panel, borrar");
}

void read_inputs(uint32_t now) {
#ifndef EU_QEMU
  static int privacy = -1;
  int p = digitalRead(PIN_PRIVACY) == HIGH;
  if (p != privacy) { privacy = p; eu_event(p ? EU_EV_PRIVACY_ON : EU_EV_PRIVACY_OFF, now); }
  if (eu_button_update(&button_a, digitalRead(PIN_BTN_A) == LOW, now)) eu_event(EU_EV_A, now);
  // B corto actúa al soltar; B largo muestra la dirección y el PIN del panel.
  bool was = button_b.stable;
  if (eu_button_update(&button_b, digitalRead(PIN_BTN_B) == LOW, now)) b_pressed = now ? now : 1;
  if (button_b.stable && b_pressed && now - b_pressed >= EU_LONG_PRESS_MS) { b_pressed = 0; eu_notice(net::notice().c_str(), now); }
  if (was && !button_b.stable && b_pressed) { b_pressed = 0; eu_event(EU_EV_B, now); }
#else
  (void)now;
#endif
  while (Serial.available()) {
    char ch = (char)Serial.read();
    if (ch == '\n' || ch == '\r') { if (line.length()) serial_command(line); line = ""; }
    else if (line.length() < 32) line += ch;
  }
}
}  // namespace

void post_event(int event) { xQueueSend(events, &event, pdMS_TO_TICKS(100)); }
bool local_result_available() { return local_ready && !busy && capture.data; }
void local_result_done() { if (local_ready.exchange(false) && !busy) capture.wipe(); }

void setup() {
#ifndef EU_QEMU
  pinMode(PIN_LED, OUTPUT);
  digitalWrite(PIN_LED, LOW);
  pinMode(PIN_BTN_A, INPUT_PULLUP);
  pinMode(PIN_BTN_B, INPUT_PULLUP);
  pinMode(PIN_PRIVACY, INPUT_PULLUP);
#endif
  Serial.begin(115200);
  events = xQueueCreate(16, sizeof(int));
  jobs = xQueueCreate(4, sizeof(int));
  answers = xQueueCreate(1, sizeof(Answer));
  settings_load();
  eu_init(millis());
  eu_set_mirror(settings.mirror_h, settings.mirror_v);
  Serial.printf("\nEurelio Vision %s · prototipo educativo, no es un dispositivo médico\n", FW_VERSION);
  Serial.println(display::begin() ? "OLED: ok" : "OLED: no responde en 0x3C");
  xTaskCreatePinnedToCore(worker, "capturas", 16384, nullptr, 1, nullptr, 0);
  net::begin();
  xTaskCreatePinnedToCore([](void *) { for (;;) { net::loop(); vTaskDelay(pdMS_TO_TICKS(100)); } }, "red", 8192, nullptr, 1, nullptr, 0);
  panel::begin();
  print_status();
}

void loop() {
  uint32_t now = millis();
  static bool greeted = false;
  static uint32_t next_frame = 0, next_probe = 5000;

  read_inputs(now);
  for (int e; xQueueReceive(events, &e, 0) == pdTRUE;) eu_event(e, now);
  static Answer a;
  if (xQueueReceive(answers, &a, 0) == pdTRUE) eu_answer(a.text, a.demo, now);
  eu_tick(now);
  run_actions();
  capture_allowed = eu_capture_allowed() != 0;
  led(eu_led());
  if (local_ready && now - local_since > LOCAL_RESULT_MS) local_result_done();
  if (!greeted && eu_screen() != EU_BOOT) {
    greeted = true;
    if (net::setup_mode()) eu_notice(net::notice().c_str(), now);
  }
  if ((int32_t)(now - next_frame) >= 0) { next_frame = now + 40; display::show(eu_panel_buffer()); }
  if ((int32_t)(now - next_probe) >= 0) { next_probe = now + 5000; if (!display::present()) display::begin(); }
  panel::loop();
  delay(2);
}
