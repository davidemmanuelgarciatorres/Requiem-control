#include "eu_core.h"
#include "eu_font.h"

namespace {

constexpr int MAX_LINES = 80;
constexpr int QUEUE = 8;

struct State {
  int screen, kind, page, pages, link, privacy, demo, granted, local;
  uint32_t since, now;
  char text[EU_TEXT_MAX + 1];
  char notice[128];
  uint16_t line_start[MAX_LINES], line_end[MAX_LINES];
  int lines;
  int queue[QUEUE];
  int q_head, q_count;
  int mirror_h, mirror_v;
  const char *error;
  uint8_t fb[EU_FB_SIZE], panel[EU_FB_SIZE];
};

State s;
char input[EU_TEXT_MAX + 1];

void push(int action) {
  if (s.q_count < QUEUE) s.queue[(s.q_head + s.q_count++) % QUEUE] = action;
}

void go(int screen) {
  s.screen = screen;
  s.since = s.now;
}

// Tiempo en la pantalla actual. Si el reloj recibido va unos milisegundos atrás del último evento, es 0 y no un
// número enorme por desbordamiento (sin esto, la pantalla de permiso se cancelaba sola).
uint32_t elapsed() {
  uint32_t t = s.now - s.since;
  return t > 0x80000000u ? 0 : t;
}

int length(const char *t) {
  int n = 0;
  while (t[n]) n++;
  return n;
}

// Lee un punto de código UTF-8. Los bytes inválidos se devuelven como '?', nunca se lee fuera del texto.
uint32_t decode(const char *t, int end, int &i) {
  uint8_t c = (uint8_t)t[i++];
  if (c < 0x80) return c;
  int extra = (c >= 0xF0 && c < 0xF8) ? 3 : (c >= 0xE0) ? 2 : (c >= 0xC2) ? 1 : 0;
  if (!extra || c >= 0xF8) return '?';
  uint32_t code = c & (0x3F >> extra);
  for (int k = 0; k < extra; k++) {
    if (i >= end || ((uint8_t)t[i] & 0xC0) != 0x80) return '?';
    code = (code << 6) | ((uint8_t)t[i++] & 0x3F);
  }
  return code;
}

const uint8_t *glyph(uint32_t code) {
  if (code >= 32 && code < 127) return EU_FONT_ASCII[code - 32];
  for (const auto &g : EU_FONT_EXTRA)
    if (g.code == code) return g.col;
  return EU_FONT_ASCII['?' - 32];
}

void clear() {
  for (auto &b : s.fb) b = 0;
}

void pixel(int x, int y, int on) {
  if (x < 0 || y < 0 || x >= EU_WIDTH || y >= EU_HEIGHT) return;
  uint8_t bit = (uint8_t)(1u << (y & 7));
  uint8_t &b = s.fb[(y >> 3) * EU_WIDTH + x];
  b = on ? (uint8_t)(b | bit) : (uint8_t)(b & ~bit);
}

void rect(int x, int y, int w, int h) {
  for (int i = 0; i < w; i++) for (int j = 0; j < h; j++) pixel(x + i, y + j, 1);
}

void write_range(const char *t, int from, int to, int col, int row, bool invert = false) {
  int x = col * 6 + 2, i = from;
  while (i < to) {
    const uint8_t *g = glyph(decode(t, to, i));
    for (int cx = 0; cx < 5; cx++) if (x + cx < EU_WIDTH) s.fb[row * EU_WIDTH + x + cx] = g[cx];
    x += 6;
  }
  if (invert) for (int k = 0; k < EU_WIDTH; k++) s.fb[row * EU_WIDTH + k] ^= 0xFF;
}

void write(const char *t, int row, bool invert = false) { write_range(t, 0, length(t), 0, row, invert); }

void write_center(const char *t, int row, bool invert = false) {
  int n = 0, i = 0, len = length(t);
  while (i < len) { decode(t, len, i); n++; }
  int col = n >= EU_COLS ? 0 : (EU_COLS - n) / 2;
  write_range(t, 0, len, col, row, invert);
}

// Parte el texto en renglones de EU_COLS sin cortar palabras (salvo las que no caben enteras).
void wrap() {
  s.lines = 0;
  int len = length(s.text), i = 0;
  while (i < len && s.lines < MAX_LINES) {
    while (i < len && s.text[i] == ' ') i++;
    if (i >= len) break;
    int start = i, cols = 0, last_space = -1, end = i;
    while (i < len && s.text[i] != '\n' && cols < EU_COLS) {
      if (s.text[i] == ' ') last_space = i;
      decode(s.text, len, i);
      cols++;
      end = i;
    }
    bool cut = i < len && s.text[i] != '\n' && s.text[i] != ' ';
    if (cut && last_space > start) { end = last_space; i = last_space + 1; }
    while (end > start && s.text[end - 1] == ' ') end--;
    s.line_start[s.lines] = (uint16_t)start;
    s.line_end[s.lines++] = (uint16_t)end;
    if (i < len && s.text[i] == '\n') i++;
  }
  // La última página siempre es el aviso, por eso se suma una.
  const int per_page = EU_ROWS - 1;
  s.pages = (s.lines + per_page - 1) / per_page + 1;
}

void draw_answer() {
  // Encabezado: "DEMO 1/3" o "IA 1/3"
  char head[EU_COLS + 1];
  int n = 0;
  const char *tag = s.demo ? "DEMO " : "IA ";
  while (tag[n]) { head[n] = tag[n]; n++; }
  auto number = [&](int v) { if (v > 9 && n < EU_COLS) head[n++] = (char)('0' + v / 10); if (n < EU_COLS) head[n++] = (char)('0' + v % 10); };
  number(s.page + 1);
  if (n < EU_COLS) head[n++] = '/';
  number(s.pages);
  head[n] = 0;
  write(head, 0, true);
  if (s.page == s.pages - 1) {
    write("No es", 1);
    write("diagnósti-", 2);
    write("co médico.", 3);
    return;
  }
  const int per_page = EU_ROWS - 1;
  for (int r = 0; r < per_page; r++) {
    int k = s.page * per_page + r;
    if (k < s.lines) write_range(s.text, s.line_start[k], s.line_end[k], 0, r + 1);
  }
}

void draw() {
  clear();
  switch (s.screen) {
    case EU_BOOT:
      write_center("EURELIO", 0);
      write_center("VISION V1", 1);
      write_center("Prototipo", 3);
      break;
    case EU_HOME:
      write_center(s.link ? "LISTO" : "SIN ENLACE", 0, true);
      write("A  Hablar", 1);
      write("B  Foto", 2);
      write(s.link ? "En línea" : "Buscando…", 3);
      break;
    case EU_CONSENT: {
      write_center("PERMISO", 0, true);
      write(s.kind == EU_KIND_PHOTO ? "¿Una foto?" : "¿Audio 8s?", 1);
      write("A=Sí  B=No", 2);
      uint32_t used = elapsed();
      uint32_t left = used < EU_CONSENT_TIMEOUT_MS ? EU_CONSENT_TIMEOUT_MS - used : 0;
      rect(2, 28, (int)(60 * left / EU_CONSENT_TIMEOUT_MS), 2);
      break;
    }
    case EU_CAPTURE: {
      write_center(s.kind == EU_KIND_PHOTO ? "FOTO" : "GRABANDO", 0, true);
      write("A  Listo", 1);
      write("B  Borrar", 2);
      if (s.kind == EU_KIND_AUDIO) {
        uint32_t t = elapsed();
        if (t > EU_AUDIO_MAX_MS) t = EU_AUDIO_MAX_MS;
        rect(2, 28, (int)(60 * t / EU_AUDIO_MAX_MS), 2);
      }
      break;
    }
    case EU_SENDING: {
      write_center("Enviando", 1);
      int k = (int)(elapsed() / 200) % 5;
      for (int i = 0; i < 5; i++) rect(17 + i * 7, 20, 2 + (i == k), 2 + (i == k));
      break;
    }
    case EU_ANSWER: draw_answer(); break;
    case EU_PRIVACY:
      write_center("PRIVADO", 0, true);
      write("Cámara y", 1);
      write("micrófono", 2);
      write("bloqueados", 3);
      break;
    case EU_ERROR:
      write_center("AVISO", 0, true);
      write(s.error, 1);
      write("A  Volver", 3);
      break;
    case EU_TEST:
      for (int x = 0; x < EU_WIDTH; x++) for (int y = 0; y < EU_HEIGHT; y++)
        if (x == 0 || y == 0 || x == EU_WIDTH - 1 || y == EU_HEIGHT - 1 || (x < 16 && ((x ^ y) & 1))) pixel(x, y, 1);
      write_range("PRUEBA", 0, 6, 3, 1);
      write_range("A sale", 0, 6, 3, 2);
      break;
    case EU_NOTICE: {
      int i = 0, len = length(s.notice);
      for (int row = 0; row < EU_ROWS && i < len; row++) {
        int start = i, cols = 0;
        while (i < len && s.notice[i] != '\n' && cols < EU_COLS) { decode(s.notice, len, i); cols++; }
        write_range(s.notice, start, i, 0, row);
        if (i < len && s.notice[i] == '\n') i++;
      }
      break;
    }
  }
}

void fail(const char *message) {
  s.error = message;
  s.granted = 0;
  push(EU_ACT_DISCARD);
  go(EU_ERROR);
}

void home() {
  s.kind = EU_KIND_NONE;
  s.granted = 0;
  go(s.privacy ? EU_PRIVACY : EU_HOME);
}

void ask(int kind, int local = 0) {
  if (s.privacy) return go(EU_PRIVACY);
  s.local = local;
  if (!s.link && !local) { s.kind = EU_KIND_NONE; s.error = "Sin enlace"; return go(EU_ERROR); }
  s.kind = kind;
  s.granted = 0;
  go(EU_CONSENT);
}

void next_page() {
  if (s.page + 1 < s.pages) s.page++;
  else home();
}

}  // namespace

extern "C" {

void eu_init(uint32_t now) {
  int h = s.mirror_h, v = s.mirror_v;
  uint8_t *raw = (uint8_t *)&s;
  for (unsigned i = 0; i < sizeof(s); i++) raw[i] = 0;
  s.mirror_h = h;
  s.mirror_v = v;
  s.error = "";
  s.pages = 1;
  s.privacy = 1;  // hasta leer el interruptor, se supone privado
  s.now = now;
  go(EU_BOOT);
  draw();
}

void eu_event(int event, uint32_t now) {
  s.now = now;
  // La privacidad manda sobre todo lo demás.
  if (event == EU_EV_PRIVACY_ON) {
    s.privacy = 1;
    if (s.screen == EU_CAPTURE || s.screen == EU_SENDING || s.screen == EU_CONSENT) push(EU_ACT_DISCARD);
    if (s.screen != EU_BOOT && s.screen != EU_NOTICE) home();
    draw();
    return;
  }
  if (event == EU_EV_PRIVACY_OFF) {
    s.privacy = 0;
    if (s.screen == EU_PRIVACY) home();
    draw();
    return;
  }
  if (event == EU_EV_LINK_UP) { s.link = 1; draw(); return; }
  if (event == EU_EV_LINK_DOWN) { s.link = 0; draw(); return; }

  switch (s.screen) {
    case EU_BOOT: break;
    case EU_PRIVACY:
      if (event == EU_EV_TEST_DISPLAY) go(EU_TEST);
      break;
    case EU_HOME:
      if (event == EU_EV_A || event == EU_EV_REQ_AUDIO) ask(EU_KIND_AUDIO);
      else if (event == EU_EV_B || event == EU_EV_REQ_PHOTO) ask(EU_KIND_PHOTO);
      else if (event == EU_EV_TEST_DISPLAY) go(EU_TEST);
      else if (event == EU_EV_REPEAT && s.lines) { s.page = 0; go(EU_ANSWER); }
      else if (event == EU_EV_TEST_AUDIO) ask(EU_KIND_AUDIO, 1);
      else if (event == EU_EV_TEST_PHOTO) ask(EU_KIND_PHOTO, 1);
      break;
    case EU_CONSENT:
      if (event == EU_EV_A) {
        s.granted = 1;
        push(s.kind == EU_KIND_PHOTO ? EU_ACT_TAKE_PHOTO : EU_ACT_START_AUDIO);
        go(EU_CAPTURE);
      } else if (event == EU_EV_B) home();
      break;
    case EU_CAPTURE:
      if (event == EU_EV_A && s.kind == EU_KIND_AUDIO) push(EU_ACT_STOP_AUDIO);
      else if (event == EU_EV_B) { push(EU_ACT_DISCARD); home(); }
      else if (event == EU_EV_CAPTURED) {
        s.granted = 0;
        if (s.local) { push(EU_ACT_KEEP_LOCAL); home(); }
        else { push(EU_ACT_SEND); go(EU_SENDING); }
      }
      else if (event == EU_EV_CAPTURE_FAIL) fail("No capturó");
      break;
    case EU_SENDING:
      if (event == EU_EV_B) { push(EU_ACT_DISCARD); home(); }
      else if (event == EU_EV_SEND_FAIL) fail("No se envió");
      // Un comando de voz llega como respuesta al audio enviado.
      else if (event == EU_EV_REQ_PHOTO) ask(EU_KIND_PHOTO);
      else if (event == EU_EV_REQ_AUDIO) ask(EU_KIND_AUDIO);
      else if (event == EU_EV_CLOSE) home();
      else if (event == EU_EV_REPEAT || event == EU_EV_NEXT) {
        if (!s.lines) { home(); break; }
        if (event == EU_EV_REPEAT) s.page = 0;
        else if (s.page + 1 < s.pages) s.page++;
        go(EU_ANSWER);
      }
      break;
    case EU_ANSWER:
      if (event == EU_EV_A || event == EU_EV_NEXT) next_page();
      else if (event == EU_EV_B || event == EU_EV_CLOSE) home();
      else if (event == EU_EV_REPEAT) s.page = 0;
      break;
    case EU_ERROR:
    case EU_TEST:
    case EU_NOTICE:
      if (event == EU_EV_A || event == EU_EV_B) home();
      break;
  }
  draw();
}

void eu_tick(uint32_t now) {
  s.now = now;
  uint32_t t = elapsed();
  if (s.screen == EU_BOOT && t > 1800) home();
  else if (s.screen == EU_CONSENT && t >= EU_CONSENT_TIMEOUT_MS) home();  // el silencio es un "no"
  else if (s.screen == EU_CAPTURE && s.kind == EU_KIND_AUDIO && t > EU_AUDIO_MAX_MS + 2000) fail("No capturó");
  else if (s.screen == EU_CAPTURE && s.kind == EU_KIND_PHOTO && t > 6000) fail("No capturó");
  else if (s.screen == EU_SENDING && t > EU_SEND_TIMEOUT_MS) fail("Sin respu.");
  draw();
}

void eu_answer(const char *utf8, int demo, uint32_t now) {
  s.now = now;
  if (s.screen != EU_SENDING) return;  // una respuesta que nadie espera no se muestra
  int n = 0;
  while (utf8[n] && n < EU_TEXT_MAX) { s.text[n] = utf8[n]; n++; }
  if (n == EU_TEXT_MAX) while (n > 0 && ((uint8_t)s.text[n - 1] & 0xC0) == 0x80) n--;  // no cortar un carácter
  if (n == EU_TEXT_MAX || (n > 0 && ((uint8_t)s.text[n - 1] >= 0xC0))) n--;
  s.text[n] = 0;
  s.demo = demo ? 1 : 0;
  s.page = 0;
  wrap();
  go(EU_ANSWER);
  draw();
}

void eu_notice(const char *utf8, uint32_t now) {
  s.now = now;
  if (s.screen != EU_HOME && s.screen != EU_PRIVACY && s.screen != EU_BOOT && s.screen != EU_NOTICE) return;
  unsigned n = 0;
  while (utf8[n] && n < sizeof(s.notice) - 1) { s.notice[n] = utf8[n]; n++; }
  s.notice[n] = 0;
  go(EU_NOTICE);
  draw();
}

int eu_next_action(void) {
  if (!s.q_count) return EU_ACT_NONE;
  int a = s.queue[s.q_head];
  s.q_head = (s.q_head + 1) % QUEUE;
  s.q_count--;
  return a;
}

int eu_screen(void) { return s.screen; }
int eu_kind(void) { return s.kind; }
int eu_led(void) { return s.screen == EU_CAPTURE; }
int eu_capture_allowed(void) { return s.granted && !s.privacy && s.screen == EU_CAPTURE; }
int eu_page(void) { return s.page; }
int eu_pages(void) { return s.pages; }
void eu_set_mirror(int h, int v) { s.mirror_h = h; s.mirror_v = v; }
const uint8_t *eu_framebuffer(void) { return s.fb; }

const uint8_t *eu_panel_buffer(void) {
  for (int p = 0; p < EU_HEIGHT / 8; p++) for (int x = 0; x < EU_WIDTH; x++) {
    uint8_t b = s.fb[(s.mirror_v ? EU_HEIGHT / 8 - 1 - p : p) * EU_WIDTH + (s.mirror_h ? EU_WIDTH - 1 - x : x)];
    if (s.mirror_v) {
      b = (uint8_t)((b & 0xF0) >> 4 | (b & 0x0F) << 4);
      b = (uint8_t)((b & 0xCC) >> 2 | (b & 0x33) << 2);
      b = (uint8_t)((b & 0xAA) >> 1 | (b & 0x55) << 1);
    }
    s.panel[p * EU_WIDTH + x] = b;
  }
  return s.panel;
}

char *eu_text_buffer(void) { return input; }

uint32_t eu_rms(const int16_t *x, uint32_t n) {
  if (!n) return 0;
  uint64_t sum = 0;
  for (uint32_t i = 0; i < n; i++) sum += (uint64_t)((int64_t)x[i] * x[i]);
  uint64_t v = sum / n, r = 0, bit = 1ull << 32;
  while (bit > v) bit >>= 2;
  while (bit) {
    if (v >= r + bit) { v -= r + bit; r = (r >> 1) + bit; }
    else r >>= 1;
    bit >>= 2;
  }
  return (uint32_t)r;
}

int eu_dbfs(const int16_t *x, uint32_t n) {
  uint32_t r = eu_rms(x, n);
  if (!r) return -96;
  // 20·log10(r/32768) con enteros: cada duplicación son 6.02 dB; el resto se interpola linealmente (error < 0.6 dB).
  int e = 0;
  while ((r >> (e + 1))) e++;
  int frac = (int)(((uint64_t)(r - (1u << e)) * 602) >> e);
  int centi = (e - 15) * 602 + frac;
  int db = (centi - 50) / 100;
  return db < -96 ? -96 : db > 0 ? 0 : db;
}

void eu_wav_header(uint8_t o[44], uint32_t bytes, uint32_t rate) {
  auto u32 = [&](int at, uint32_t v) { for (int i = 0; i < 4; i++) o[at + i] = (uint8_t)(v >> (8 * i)); };
  auto tag = [&](int at, const char *t) { for (int i = 0; i < 4; i++) o[at + i] = (uint8_t)t[i]; };
  tag(0, "RIFF"); u32(4, 36 + bytes); tag(8, "WAVE"); tag(12, "fmt "); u32(16, 16);
  u32(20, 1u | (1u << 16));            // PCM, 1 canal
  u32(24, rate); u32(28, rate * 2);
  u32(32, 2u | (16u << 16));           // 2 bytes por muestra, 16 bits
  tag(36, "data"); u32(40, bytes);
}

int eu_button_update(eu_button_t *b, int pressed, uint32_t now) {
  uint8_t p = pressed ? 1 : 0;
  if (p != b->last) { b->last = p; b->changed = now; }
  if (p != b->stable && now - b->changed >= 25) { b->stable = p; return p; }
  return 0;
}

}  // extern "C"
