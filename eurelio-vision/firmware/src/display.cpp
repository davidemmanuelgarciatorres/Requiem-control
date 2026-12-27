// Controlador mínimo del SSD1306 de 64×32 por I²C.
#include <Wire.h>

#include "app.h"
#include "pins.h"

namespace {
constexpr uint8_t ADDRESS = 0x3C;
constexpr uint8_t COLUMN_OFFSET = 32;  // el panel de 64 columnas va centrado en la memoria de 128 del SSD1306
bool found = false;
uint8_t last[EU_FB_SIZE];
bool dirty = true;

#ifndef EU_QEMU
bool command(std::initializer_list<uint8_t> bytes) {
  Wire.beginTransmission(ADDRESS);
  Wire.write(0x00);
  for (uint8_t b : bytes) Wire.write(b);
  return Wire.endTransmission() == 0;
}
#endif
}  // namespace

namespace display {

bool begin() {
#ifdef EU_QEMU
  return false;
#else
  Wire.begin(PIN_SDA, PIN_SCL, 400000);
  Wire.setTimeOut(20);
  found = command({0xAE, 0xD5, 0x80, 0xA8, 0x1F, 0xD3, 0x00, 0x40, 0x8D, 0x14, 0x20, 0x00, 0xA1, 0xC8, 0xDA, 0x12, 0x81,
                   settings.contrast, 0xD9, 0xF1, 0xDB, 0x40, 0xA4, 0xA6, 0x2E, 0xAF});
  dirty = true;
  return found;
#endif
}

void show(const uint8_t *buffer) {
#ifndef EU_QEMU
  if (!found || (!dirty && !memcmp(last, buffer, EU_FB_SIZE))) return;
  if (!command({0x21, COLUMN_OFFSET, COLUMN_OFFSET + EU_WIDTH - 1, 0x22, 0, EU_HEIGHT / 8 - 1})) {
    found = false;  // cable suelto: se reintenta en loop()
    return;
  }
  for (int i = 0; i < EU_FB_SIZE; i += 32) {
    Wire.beginTransmission(ADDRESS);
    Wire.write(0x40);
    Wire.write(buffer + i, 32);
    Wire.endTransmission();
  }
#endif
  memcpy(last, buffer, EU_FB_SIZE);
  dirty = false;
}

void contrast(uint8_t value) {
#ifndef EU_QEMU
  if (found) command({0x81, value});
#else
  (void)value;
#endif
}

bool present() { return found; }

}  // namespace display
