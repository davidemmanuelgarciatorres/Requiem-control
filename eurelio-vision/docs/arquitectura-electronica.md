# Arquitectura

```
  Gafas (ESP32-S3)                    Puente (Python)                 Plataforma central
  ─────────────────                   ─────────────────               ───────────────────
  botones, privacidad, LED            comprueba token y permiso       todavía no existe en
  cámara, micrófono, OLED   Wi-Fi     voz a texto (demo o Vosk)       este repositorio;
  núcleo: pantallas y     ───────►    filtro de uso no médico  HTTPS  contrato listo para
  permisos                  HTTP      respuestas demo        ───────► conectarla
                          ◄───────    registro sin contenido
```

El mismo núcleo en C++ (`core/eu_core.cpp`) decide pantallas y permisos en tres lugares: el ESP32, el simulador (como
WebAssembly) y las pruebas. Lo que pruebas en el navegador es el código que corre en la placa.

## Electrónica

Diagrama: [SVG](../exports/diagramas/eurelio-vision-v1.svg) y [PDF](../exports/diagramas/eurelio-vision-v1.pdf). Se genera
desde `data/wiring.json`, igual que el del simulador, y `tools/check_wiring.py` lo compara con `firmware/src/pins.h`.

| Función | Pin | GPIO | Protocolo |
|---|---|---|---|
| OLED datos / reloj | D4 / D5 | 5 / 6 | I²C a 400 kHz, dirección 0x3C, 3.3 V |
| Botón A / Botón B | D0 / D1 | 1 / 2 | Entrada con pull-up interno |
| Privacidad | D7 | 44 | Entrada con pull-up; abierta = privado |
| LED de captura | D3 | 4 | Salida, 330 Ω, 3.9 mA |
| Micrófono | interno | 42 reloj, 41 datos | PDM a 16 kHz |
| Cámara | interno | 14 pines | DVP de 8 bits |
| Computadora | USB-C | — | USB 2.0, programación y monitor serie |

Se dejan libres GPIO3 (pin de arranque), GPIO43 (transmite al arrancar) y GPIO7, 8, 9 y 21 (microSD).

**Energía.** Una sola entrada: 5 V por USB-C. El regulador de la XIAO da 3.3 V. Pico estimado de 362 mA: 347 de la placa con
cámara y Wi-Fi (dato de Seeed), 12 del OLED y 3 del LED. Cabe en los 500 mA de un puerto USB 2.0. Hay que medirlo.

**Por qué no hay batería.** Una celda de litio exige protección, cargador adecuado, fusible y una carcasa que evite
aplastarla, todo pegado a la cabeza. Va en la V2 con un paquete protegido, no improvisada.

## Privacidad por diseño

1. Arranca en privado hasta leer el interruptor.
2. Cada captura pasa por la pantalla de permiso y el botón A. Un comando de voz también. Se probó con 2 millones de
   eventos al azar sin una sola captura no autorizada.
3. El LED enciende antes de capturar.
4. La captura vive en la memoria RAM y se sobrescribe con ceros al enviarse, cancelarse o a los 60 s.
5. El puente rechaza audio o imagen sin la cabecera de permiso, no escribe capturas en disco y su registro guarda solo
   hora, tipo y tamaño.

El permiso cubre a quien trae las gafas. **A las demás personas hay que avisarles y pedirles permiso en voz alta.** La
tapa física existe para que puedan ver que la cámara está cerrada.

## Contrato del puente

Todas las rutas `/v1` piden `Authorization: Bearer <token>`.

| Ruta | Cuerpo | Respuesta |
|---|---|---|
| `GET /health` | — | `{"ok": true, "demo": true}` |
| `POST /v1/hello` | Estado del equipo, JSON | `{"ok": true}` |
| `POST /v1/ask/audio` | WAV mono, 16 kHz, 16 bits, máximo 400 kB | Respuesta o comando |
| `POST /v1/ask/image` | JPEG, máximo 1 MB | Respuesta |
| `POST /v1/ask/text` | `{"text": "..."}` | Respuesta o comando |
| `GET /v1/monitor` | — | Equipos y registro sin contenido |

Audio e imagen exigen además `X-Eurelio-Consent: boton-a`. Respuesta: `{"kind": "answer", "text", "demo", "blocked"}` o
`{"kind": "command", "name": "photo|ask|next|repeat|close"}`.

### Conectar la plataforma central

En este repositorio solo está Requiem Control, que es de negocio; no encontré la plataforma médica. Cuando exista,
debe ofrecer `POST {URL}/vision/ask` con `{"question"}` o `{"image_base64"}` y contestar `{"text": "..."}`:

```bash
EURELIO_AI=platform EURELIO_PLATFORM_URL=https://tu-plataforma EURELIO_PLATFORM_TOKEN=... python bridge/server.py
```

El filtro de diagnósticos y recetas se aplica también a lo que conteste la plataforma.
