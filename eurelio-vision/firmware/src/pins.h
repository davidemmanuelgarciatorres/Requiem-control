// Pines de Eurelio Vision V1. Deben coincidir con data/wiring.json (lo comprueba tools/check_wiring.py).
#pragma once

constexpr int PIN_BTN_A = 1;     // D0 · pulsado = 0 V
constexpr int PIN_BTN_B = 2;     // D1 · pulsado = 0 V
constexpr int PIN_LED = 4;       // D3 · con 330 Ω
constexpr int PIN_SDA = 5;       // D4
constexpr int PIN_SCL = 6;       // D5
constexpr int PIN_PRIVACY = 44;  // D7 · 0 V = se permite pedir permiso; abierto = privado

constexpr int PIN_MIC_CLK = 42;  // placa Sense
constexpr int PIN_MIC_DATA = 41;

// Cámara de la placa Sense: CAMERA_MODEL_XIAO_ESP32S3 en el ejemplo oficial de arduino-esp32.
constexpr int CAM_XCLK = 10, CAM_SIOD = 40, CAM_SIOC = 39, CAM_VSYNC = 38, CAM_HREF = 47, CAM_PCLK = 13;
constexpr int CAM_Y2 = 15, CAM_Y3 = 17, CAM_Y4 = 18, CAM_Y5 = 16, CAM_Y6 = 14, CAM_Y7 = 12, CAM_Y8 = 11, CAM_Y9 = 48;
