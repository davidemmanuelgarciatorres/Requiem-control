// Pruebas del núcleo. Uso: bash core/build.sh test
#include "eu_core.h"
#include <cmath>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>

static int fails = 0, checks = 0;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("  FALLA %s:%d  %s\n", __FILE__, __LINE__, #c); } } while (0)

static uint32_t t;
static std::vector<int> actions() { std::vector<int> v; int a; while ((a = eu_next_action())) v.push_back(a); return v; }
static void ready() { t = 0; actions(); eu_init(t); t = 2000; eu_event(EU_EV_PRIVACY_OFF, t); eu_event(EU_EV_LINK_UP, t); eu_tick(t); }
static bool is(std::vector<int> v, std::vector<int> w) { return v == w; }

static void test_consent() {
  ready();
  CHECK(eu_screen() == EU_HOME);
  eu_event(EU_EV_A, t);
  CHECK(eu_screen() == EU_CONSENT && actions().empty() && !eu_led() && !eu_capture_allowed());
  eu_event(EU_EV_A, t);
  CHECK(is(actions(), {EU_ACT_START_AUDIO}) && eu_led() && eu_capture_allowed());
  eu_event(EU_EV_A, t);
  CHECK(is(actions(), {EU_ACT_STOP_AUDIO}));
  eu_event(EU_EV_CAPTURED, t);
  CHECK(is(actions(), {EU_ACT_SEND}) && eu_screen() == EU_SENDING && !eu_led() && !eu_capture_allowed());
  eu_answer("Hola", 1, t);
  CHECK(eu_screen() == EU_ANSWER && eu_pages() == 2);
  eu_event(EU_EV_A, t); eu_event(EU_EV_A, t);
  CHECK(eu_screen() == EU_HOME);
  // Cada captura vuelve a pedir permiso.
  eu_event(EU_EV_B, t);
  CHECK(eu_screen() == EU_CONSENT && eu_kind() == EU_KIND_PHOTO && actions().empty());
  eu_event(EU_EV_B, t);
  CHECK(eu_screen() == EU_HOME && actions().empty());
  // Sin respuesta en 15 s se entiende "no".
  eu_event(EU_EV_B, t); t += EU_CONSENT_TIMEOUT_MS; eu_tick(t);
  CHECK(eu_screen() == EU_HOME && actions().empty());
}

static void test_privacy() {
  t = 0; actions(); eu_init(t); t = 2000; eu_tick(t);
  CHECK(eu_screen() == EU_PRIVACY);              // arranca bloqueado hasta leer el interruptor
  for (int e = EU_EV_A; e <= EU_EV_TEST_PHOTO; e++) if (e != EU_EV_PRIVACY_OFF && e != EU_EV_TEST_DISPLAY) eu_event(e, t);
  CHECK(eu_screen() == EU_PRIVACY && actions().empty());
  ready(); eu_event(EU_EV_A, t); eu_event(EU_EV_A, t); actions();
  eu_event(EU_EV_PRIVACY_ON, t);                 // en plena grabación: se corta y se borra
  CHECK(is(actions(), {EU_ACT_DISCARD}) && !eu_led() && !eu_capture_allowed() && eu_screen() == EU_PRIVACY);
  ready(); eu_event(EU_EV_A, t); eu_event(EU_EV_A, t); eu_event(EU_EV_CAPTURED, t); actions();
  eu_event(EU_EV_PRIVACY_ON, t);
  CHECK(is(actions(), {EU_ACT_DISCARD}));
  eu_answer("tarde", 1, t);                      // una respuesta tardía ya no se muestra
  CHECK(eu_screen() == EU_PRIVACY);
}

// Recorre al azar millones de secuencias y comprueba la regla central: no hay captura sin botón A en el consentimiento.
static void test_invariant() {
  uint32_t r = 12345;
  auto rnd = [&]() { r ^= r << 13; r ^= r >> 17; r ^= r << 5; return r; };
  t = 0; actions(); eu_init(0);
  int captures = 0, bad = 0;
  bool priv = true;
  for (int i = 0; i < 2000000; i++) {
    t += rnd() % 400;
    int before = eu_screen(), ev = 0;
    uint32_t k = rnd() % 22;
    if (k == 20) eu_notice("Red:\nEurelio", t);
    else if (k < 17 && k != 15) { ev = 1 + (int)k; eu_event(ev, t); }
    else if (k == 15) eu_answer("Texto de prueba con acentos: áéíóú", 1, t);
    else eu_tick(t);
    if (ev == EU_EV_PRIVACY_ON) priv = true;
    if (ev == EU_EV_PRIVACY_OFF) priv = false;
    for (int a; (a = eu_next_action());) if (a == EU_ACT_START_AUDIO || a == EU_ACT_TAKE_PHOTO) {
      captures++;
      if (before != EU_CONSENT || ev != EU_EV_A || priv || !eu_led()) bad++;
    }
    if (eu_capture_allowed() && (priv || !eu_led())) bad++;
  }
  CHECK(bad == 0); CHECK(captures > 1000);
}

static void to_answer(const char *text, int demo = 1) { ready(); eu_event(EU_EV_A, t); eu_event(EU_EV_A, t); eu_event(EU_EV_CAPTURED, t); actions(); eu_answer(text, demo, t); }

static void test_text() {
  to_answer("Uno dos tres cuatro cinco seis siete ocho nueve");
  CHECK(eu_pages() == 3);                        // 6 renglones → 2 páginas + aviso final
  to_answer(""); CHECK(eu_pages() == 1);
  std::string big; for (int i = 0; i < 2000; i++) big += "ñ";
  to_answer(big.c_str()); CHECK(eu_screen() == EU_ANSWER);
  to_answer("\xff\xc3\xe2\x82 \xf0\x9f\x98\x80 fin"); CHECK(eu_screen() == EU_ANSWER);  // UTF-8 dañado y emoji
  to_answer("a\n\n\nb"); CHECK(eu_pages() >= 2);
  std::string many; for (int i = 0; i < 300; i++) many += "a\n";
  to_answer(many.c_str()); for (int i = 0; i < 60; i++) eu_event(EU_EV_NEXT, t);
  CHECK(eu_screen() == EU_HOME);
}

static void test_commands_and_errors() {
  ready(); eu_event(EU_EV_A, t); eu_event(EU_EV_A, t); eu_event(EU_EV_CAPTURED, t); actions();
  eu_event(EU_EV_REQ_PHOTO, t);                  // "tomar foto" dicho por voz: igual pide permiso
  CHECK(eu_screen() == EU_CONSENT && eu_kind() == EU_KIND_PHOTO && actions().empty());
  ready(); eu_event(EU_EV_LINK_DOWN, t); eu_event(EU_EV_A, t);
  CHECK(eu_screen() == EU_ERROR && actions().empty());
  ready(); eu_event(EU_EV_A, t); eu_event(EU_EV_A, t); eu_event(EU_EV_CAPTURED, t); actions();
  t += EU_SEND_TIMEOUT_MS + 1; eu_tick(t);
  CHECK(eu_screen() == EU_ERROR && is(actions(), {EU_ACT_DISCARD}));
  ready(); eu_event(EU_EV_TEST_DISPLAY, t); CHECK(eu_screen() == EU_TEST);
  eu_event(EU_EV_REQ_AUDIO, t); CHECK(eu_screen() == EU_TEST);
}

static void test_clock() {
  ready(); eu_event(EU_EV_A, t + 5); eu_tick(t);                             // reloj del ciclo 5 ms atrasado
  CHECK(eu_screen() == EU_CONSENT);
  eu_event(EU_EV_A, t + 9); eu_tick(t); CHECK(eu_screen() == EU_CAPTURE);
  actions(); eu_init(0xFFFFFF00u); eu_tick(0xFFFFFF00u + 2000);             // millis() da la vuelta a los 49.7 días
  eu_event(EU_EV_PRIVACY_OFF, 2000); eu_event(EU_EV_LINK_UP, 2000); eu_event(EU_EV_A, 0xFFFFFFF0u);
  eu_tick(100); CHECK(eu_screen() == EU_CONSENT);
  eu_tick(0xFFFFFFF0u + EU_CONSENT_TIMEOUT_MS); CHECK(eu_screen() == EU_HOME);
}

static void test_local_and_notice() {
  ready(); eu_event(EU_EV_LINK_DOWN, t); eu_event(EU_EV_TEST_PHOTO, t);   // la prueba de cámara funciona sin puente…
  CHECK(eu_screen() == EU_CONSENT && actions().empty());                    // …pero igual pide permiso
  eu_event(EU_EV_A, t); CHECK(is(actions(), {EU_ACT_TAKE_PHOTO}));
  eu_event(EU_EV_CAPTURED, t); CHECK(is(actions(), {EU_ACT_KEEP_LOCAL}) && eu_screen() == EU_HOME);
  eu_event(EU_EV_LINK_UP, t); eu_event(EU_EV_A, t); eu_event(EU_EV_A, t); actions();
  eu_event(EU_EV_CAPTURED, t); CHECK(is(actions(), {EU_ACT_SEND}));         // lo local no se queda pegado
  eu_notice("no", t); CHECK(eu_screen() == EU_SENDING);
  ready(); eu_notice("Panel\n192.168.100.25\nPIN 123456", t); CHECK(eu_screen() == EU_NOTICE);
  eu_event(EU_EV_PRIVACY_ON, t); CHECK(eu_screen() == EU_NOTICE);
  eu_event(EU_EV_A, t); CHECK(eu_screen() == EU_PRIVACY && actions().empty());
}

static void test_mirror() {
  ready(); eu_event(EU_EV_TEST_DISPLAY, t);
  auto px = [](const uint8_t *b, int x, int y) { return b[(y >> 3) * 64 + x] >> (y & 7) & 1; };
  for (int m = 0; m < 4; m++) {
    eu_set_mirror(m & 1, m >> 1);
    const uint8_t *f = eu_framebuffer(), *p = eu_panel_buffer();
    int diff = 0;
    for (int x = 0; x < 64; x++) for (int y = 0; y < 32; y++) diff += px(f, x, y) != px(p, m & 1 ? 63 - x : x, m >> 1 ? 31 - y : y);
    CHECK(diff == 0);
  }
  eu_set_mirror(0, 0);
}

static void test_audio() {
  std::vector<int16_t> s(16000);
  for (int i = 0; i < 16000; i++) s[i] = (int16_t)(16384 * std::sin(i * 2 * M_PI * 440 / 16000));
  CHECK(std::abs((int)eu_rms(s.data(), 16000) - 11585) < 3);
  int worst = 0;
  for (int amp = 1; amp < 32767; amp += 7) {
    for (auto &v : s) v = (int16_t)amp;
    double real = 20 * std::log10(amp / 32768.0);
    worst = std::max(worst, (int)std::ceil(std::fabs(eu_dbfs(s.data(), 100) - real)));
  }
  CHECK(worst <= 2);
  CHECK(eu_dbfs(s.data(), 0) == -96);
  uint8_t h[44]; eu_wav_header(h, 32000, 16000);
  CHECK(!memcmp(h, "RIFF", 4) && !memcmp(h + 8, "WAVEfmt ", 8) && h[40] == 0x00 && h[41] == 0x7D && h[22] == 1 && h[34] == 16);
}

static void test_button() {
  eu_button_t b = {0, 0, 0}; int n = 0;
  for (int i = 0; i < 20; i++) n += eu_button_update(&b, i & 1, 100 + i);   // rebotes de 1 ms
  for (int i = 0; i < 50; i++) n += eu_button_update(&b, 1, 120 + i);
  for (int i = 0; i < 50; i++) n += eu_button_update(&b, 0, 200 + i);
  CHECK(n == 1);
}

int main() {
  test_consent(); test_privacy(); test_invariant(); test_text(); test_commands_and_errors(); test_clock(); test_local_and_notice(); test_mirror(); test_audio(); test_button();
  printf("núcleo: %d comprobaciones, %d fallas\n", checks, fails);
  return fails ? 1 : 0;
}
