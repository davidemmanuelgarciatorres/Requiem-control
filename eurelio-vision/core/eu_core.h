// EURELIO VISION · núcleo portable del dispositivo.
//
// Este archivo contiene TODA la lógica que decide qué se muestra y cuándo se puede capturar. No depende de
// Arduino, del sistema operativo ni de la biblioteca estándar, así que el mismo código se compila para:
//   · el ESP32-S3 (firmware/), · WebAssembly (simulator/), · la computadora (pruebas y dispositivo virtual).
//
// Regla central de privacidad: la única forma de obtener EU_ACT_START_AUDIO o EU_ACT_TAKE_PHOTO es que una persona
// pulse el botón A estando la pantalla de consentimiento a la vista y el interruptor de privacidad abierto a captura.
#pragma once
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define EU_WIDTH 64
#define EU_HEIGHT 32
#define EU_FB_SIZE (EU_WIDTH * EU_HEIGHT / 8)
#define EU_TEXT_MAX 600          // bytes UTF-8 de una respuesta (lo que sobra se corta)
#define EU_COLS 10               // caracteres por renglón (celda de 6×8)
#define EU_ROWS 4
#define EU_CONSENT_TIMEOUT_MS 15000u
#define EU_AUDIO_MAX_MS 8000u
#define EU_SEND_TIMEOUT_MS 30000u
#define EU_LONG_PRESS_MS 700u

typedef enum {
  EU_BOOT = 0,     // arranque: aviso de prototipo
  EU_HOME,         // en espera
  EU_CONSENT,      // pide permiso para UNA captura
  EU_CAPTURE,      // capturando (LED encendido)
  EU_SENDING,      // enviando y esperando respuesta
  EU_ANSWER,       // mostrando una respuesta por páginas
  EU_PRIVACY,      // interruptor de privacidad cerrado: nada se captura
  EU_ERROR,        // aviso de error
  EU_TEST,         // patrón de prueba de pantalla
  EU_NOTICE        // aviso de configuración (red, dirección y PIN del panel)
} eu_screen_t;

typedef enum { EU_KIND_NONE = 0, EU_KIND_AUDIO, EU_KIND_PHOTO } eu_kind_t;

typedef enum {
  EU_EV_A = 1,         // botón A: aceptar / siguiente / preguntar por voz
  EU_EV_B,             // botón B: cancelar / cerrar / foto
  EU_EV_PRIVACY_ON,
  EU_EV_PRIVACY_OFF,
  EU_EV_LINK_UP,       // hay comunicación con el puente
  EU_EV_LINK_DOWN,
  EU_EV_CAPTURED,      // la cámara o el micrófono terminaron
  EU_EV_CAPTURE_FAIL,
  EU_EV_SEND_FAIL,
  EU_EV_TEST_DISPLAY,
  EU_EV_REQ_AUDIO,     // petición desde el panel o un comando: solo ABRE el consentimiento
  EU_EV_REQ_PHOTO,
  EU_EV_NEXT,          // comandos de voz ya reconocidos por el puente
  EU_EV_CLOSE,
  EU_EV_REPEAT,
  EU_EV_TEST_AUDIO,    // prueba desde el panel: mismo permiso, pero la captura no se envía
  EU_EV_TEST_PHOTO
} eu_event_t;

typedef enum {
  EU_ACT_NONE = 0,
  EU_ACT_START_AUDIO,
  EU_ACT_STOP_AUDIO,   // terminar y conservar lo grabado
  EU_ACT_TAKE_PHOTO,
  EU_ACT_SEND,         // enviar la captura
  EU_ACT_DISCARD,      // borrar la captura de la memoria
  EU_ACT_KEEP_LOCAL    // captura de prueba: dejarla en memoria para que el panel la lea una vez
} eu_action_t;

void eu_init(uint32_t now_ms);
void eu_event(int event, uint32_t now_ms);
void eu_tick(uint32_t now_ms);
// Respuesta de la IA. `demo` distinto de 0 la rotula como ficticia.
void eu_answer(const char *utf8, int demo, uint32_t now_ms);
// Aviso corto (4 renglones de 10). Solo aparece en espera o en privado; A o B lo cierran.
void eu_notice(const char *utf8, uint32_t now_ms);
int eu_next_action(void);         // saca una acción de la cola; EU_ACT_NONE si no hay

int eu_screen(void);
int eu_kind(void);
int eu_led(void);                 // 1 mientras se captura
int eu_capture_allowed(void);     // 1 solo entre el consentimiento y el fin de la captura
int eu_page(void);
int eu_pages(void);
void eu_set_mirror(int horizontal, int vertical); // el combinador refleja la imagen: hay que compensarlo
const uint8_t *eu_framebuffer(void);     // formato SSD1306: 4 páginas × 64 columnas, bit 0 arriba, sin espejo
const uint8_t *eu_panel_buffer(void);    // lo mismo con el espejo aplicado: esto se envía a la pantalla
char *eu_text_buffer(void);              // memoria para pasar texto desde WebAssembly

// Utilidades de audio (PCM de 16 bits, mono).
uint32_t eu_rms(const int16_t *samples, uint32_t count);
int eu_dbfs(const int16_t *samples, uint32_t count);          // nivel en dBFS enteros, −96 a 0
void eu_wav_header(uint8_t out[44], uint32_t pcm_bytes, uint32_t sample_rate);

// Botón con antirrebote. Devuelve 1 cuando se confirma una pulsación.
typedef struct { uint8_t stable, last; uint32_t changed; } eu_button_t;
int eu_button_update(eu_button_t *b, int pressed, uint32_t now_ms);

#ifdef __cplusplus
}
#endif
