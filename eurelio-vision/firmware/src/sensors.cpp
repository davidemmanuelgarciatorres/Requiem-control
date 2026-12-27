// Cámara y micrófono. Los dos se encienden solo para una captura autorizada y se apagan al terminar.
#include "app.h"
#include "pins.h"

#ifndef EU_QEMU
#include <ESP_I2S.h>
#include <esp_camera.h>
#endif

namespace {
const char *sensor_name = "sin usar";

// Doble comprobación: además del núcleo, se lee el interruptor directamente.
bool allowed() {
#ifdef EU_QEMU
  return capture_allowed;
#else
  return capture_allowed && digitalRead(PIN_PRIVACY) == LOW;
#endif
}
}  // namespace

void Capture::wipe() {
  if (data) {
    volatile uint8_t *p = data;  // volatile: el compilador no puede quitar el borrado
    for (size_t i = 0; i < capacity; i++) p[i] = 0;
    free(data);
  }
  data = nullptr;
  size = capacity = 0;
  kind = EU_KIND_NONE;
}

bool Capture::reserve(size_t bytes) {
  wipe();
  data = static_cast<uint8_t *>(psramFound() ? ps_malloc(bytes) : malloc(bytes));
  capacity = data ? bytes : 0;
  return data != nullptr;
}

namespace sensors {

const char *camera_name() { return sensor_name; }

bool record_audio() {
#ifdef EU_QEMU
  // El emulador no tiene PSRAM: medio segundo de tono sintético.
  constexpr size_t limit = SAMPLE_RATE * 2 / 2;
#else
  constexpr size_t limit = SAMPLE_RATE * 2 * (EU_AUDIO_MAX_MS / 1000);
#endif
  if (!allowed() || !capture.reserve(WAV_HEADER + limit)) return false;
  capture.kind = EU_KIND_AUDIO;
  size_t got = 0;
  bool ok = true;
#ifdef EU_QEMU
  auto *samples = reinterpret_cast<int16_t *>(capture.data + WAV_HEADER);
  for (size_t i = 0; i < limit / 2; i++) samples[i] = (int16_t)(8000 * sinf(i * 2 * PI * 440 / SAMPLE_RATE));
  got = limit;
  delay(50);
#else
  I2SClass mic;
  mic.setPinsPdmRx(PIN_MIC_CLK, PIN_MIC_DATA);
  if (!mic.begin(I2S_MODE_PDM_RX, SAMPLE_RATE, I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_MONO)) {
    capture.wipe();
    return false;
  }
  char discard[1024];
  for (int i = 0; i < 6; i++) mic.readBytes(discard, sizeof(discard));  // ~190 ms de arranque del micrófono
  while (got < limit && !stop_audio) {
    if (!allowed()) { ok = false; break; }
    size_t want = min<size_t>(1024, limit - got);
    size_t n = mic.readBytes(reinterpret_cast<char *>(capture.data + WAV_HEADER + got), want);
    if (n == 0) { ok = false; break; }
    got += n;
  }
  mic.end();
#endif
  if (!ok || !allowed() || got == 0) {
    capture.wipe();
    return false;
  }
  eu_wav_header(capture.data, got, SAMPLE_RATE);
  capture.size = WAV_HEADER + got;
  return true;
}

bool take_photo() {
  if (!allowed()) return false;
#ifdef EU_QEMU
  static const uint8_t fake[] = {0xFF, 0xD8, 0xFF, 0xE0, 0, 4, 'E', 'U', 0xFF, 0xD9};
  if (!capture.reserve(sizeof(fake))) return false;
  memcpy(capture.data, fake, sizeof(fake));
  capture.size = sizeof(fake);
  capture.kind = EU_KIND_PHOTO;
  sensor_name = "simulada";
  return true;
#else
  camera_config_t c = {};
  c.ledc_channel = LEDC_CHANNEL_0;
  c.ledc_timer = LEDC_TIMER_0;
  c.pin_d0 = CAM_Y2; c.pin_d1 = CAM_Y3; c.pin_d2 = CAM_Y4; c.pin_d3 = CAM_Y5;
  c.pin_d4 = CAM_Y6; c.pin_d5 = CAM_Y7; c.pin_d6 = CAM_Y8; c.pin_d7 = CAM_Y9;
  c.pin_xclk = CAM_XCLK; c.pin_pclk = CAM_PCLK; c.pin_vsync = CAM_VSYNC; c.pin_href = CAM_HREF;
  c.pin_sccb_sda = CAM_SIOD; c.pin_sccb_scl = CAM_SIOC; c.pin_pwdn = -1; c.pin_reset = -1;
  c.xclk_freq_hz = 20000000;
  c.pixel_format = PIXFORMAT_JPEG;
  c.frame_size = FRAMESIZE_VGA;
  c.jpeg_quality = 12;
  c.fb_count = 1;
  c.fb_location = psramFound() ? CAMERA_FB_IN_PSRAM : CAMERA_FB_IN_DRAM;
  c.grab_mode = CAMERA_GRAB_WHEN_EMPTY;
  if (esp_camera_init(&c) != ESP_OK) return false;
  if (sensor_t *s = esp_camera_sensor_get())
    sensor_name = s->id.PID == OV3660_PID ? "OV3660" : s->id.PID == OV2640_PID ? "OV2640" : "otro sensor";
  bool ok = false;
  // Las primeras imágenes salen oscuras mientras se ajusta la exposición.
  for (int i = 0; i < 4 && allowed(); i++) {
    camera_fb_t *fb = esp_camera_fb_get();
    if (!fb) break;
    if (i == 3 && fb->format == PIXFORMAT_JPEG && capture.reserve(fb->len)) {
      memcpy(capture.data, fb->buf, fb->len);
      capture.size = fb->len;
      capture.kind = EU_KIND_PHOTO;
      ok = true;
    }
    memset(fb->buf, 0, fb->len);
    esp_camera_fb_return(fb);
  }
  esp_camera_deinit();
  if (ok && !allowed()) { capture.wipe(); ok = false; }
  return ok;
#endif
}

}  // namespace sensors
