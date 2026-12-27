# Especificaciones técnicas

> Generado desde `data/` por `tools/export_docs.mjs`. Es la misma información de las fichas del simulador.

Cada dato dice de dónde sale: **visto en búsqueda** (resultado de buscador, sin abrir la hoja de datos), **código oficial**
(repositorio del fabricante), **calculado** (modelo CAD o fórmula) o **provisional** (supuesto por confirmar midiendo).

## Óptica

Valores calculados con una lente nominal. No son mediciones.

| Dato | Valor |
|---|---|
| Lente | Biconvexa Ø25 mm, focal de 45 mm |
| Campo visual | 15.2° × 7.6° |
| Imagen virtual | A 643 mm del ojo, aumento de 14.3× |
| Altura de una letra | 1.67° |
| Distancia de la lente al ojo por el eje | 43.1 mm |
| Movimiento permitido del ojo | 13.5 × 19.3 mm |
| Borrosidad en la orilla | 0.75 píxeles, enfocado al centro |

Se descartó la lente plano-convexa Ø20 f=30 mm: El mismo trazado daba más de 8 px de borrosidad al 75 % del campo.

## Dispositivo

| Dato | Valor |
|---|---|
| Procesador | ESP32-S3, 8 MB de PSRAM y 8 MB de flash |
| Pantalla | 64 × 32 píxeles, 4 renglones de 10 letras |
| Audio | WAV mono, 16 kHz, 16 bits, hasta 8 s |
| Foto | JPEG de 640 × 480 |
| Conexión | Wi-Fi de 2.4 GHz con el puente; USB-C para energía y programación |
| Energía | 5 V por USB-C, pico estimado de 362 mA. Sin batería |
| Firmware | 1.26 MB de 3.34 MB disponibles; 61 kB de RAM estática |
| Tamaño del armazón | 141 × 10.23 × 55 mm |
| Piezas impresas | 13 archivos, 40 g en PLA macizo |

## Piezas

### Armazón frontal

Sostiene el visor frente al ojo derecho y carga todo el conjunto. Las ranuras de la ceja permiten mover el visor ±4 mm para ajustarlo a la distancia entre pupilas.

- **Modelo:** Diseño propio · armazon.stl
- **Dimensiones:** 141.0 × 10.23 × 55.0 mm (ancho × fondo × alto) (calculado)
- Volumen 7.9 cm³, unos 9.77 g en PLA macizo (calculado)
- Impresión FDM: boquilla de 0.4 mm, capa de 0.16 mm, 4 paredes (provisional)
- Formas y medidas de armazón genérico (55 mm por aro) (provisional)
- **Conexiones:** Visor: 2 tornillos M2 por la cara posterior; Módulo electrónico: 1 tornillo M2; Patillas: 2 tornillos M2 verticales
- **Consumo:** No consume (calculado)

### Patilla izquierda

Apoya el armazón en la oreja izquierda.

- **Modelo:** Diseño propio · patilla_izq.stl
- **Dimensiones:** 4.0 × 138.13 × 29.89 mm (ancho × fondo × alto) (calculado)
- Volumen 4.4 cm³, unos 5.42 g en PLA macizo (calculado)
- Impresión FDM: boquilla de 0.4 mm, capa de 0.16 mm, 4 paredes (provisional)
- Largo total de 138 mm; adaptar a cada persona (provisional)
- **Conexiones:** Armazón: tornillo M2 en la bisagra
- **Consumo:** No consume (calculado)

### Patilla derecha

Apoya en la oreja derecha y lleva los controles, la antena y el cable USB.

- **Modelo:** Diseño propio · patilla_der.stl
- **Dimensiones:** 4.0 × 138.13 × 29.89 mm (ancho × fondo × alto) (calculado)
- Volumen 4.4 cm³, unos 5.42 g en PLA macizo (calculado)
- Impresión FDM: boquilla de 0.4 mm, capa de 0.16 mm, 4 paredes (provisional)
- Largo total de 138 mm; adaptar a cada persona (provisional)
- **Conexiones:** Armazón: tornillo M2 en la bisagra; Base de controles y clips: adhesivo
- **Consumo:** No consume (calculado)

### Carcasa óptica

Mantiene pantalla, espejo, lente y combinador alineados. Si este ángulo se mueve, la imagen se pierde.

- **Modelo:** Diseño propio · carcasa_optica.stl
- **Dimensiones:** 52.7 × 28.4 × 45.5 mm (ancho × fondo × alto) (calculado)
- Volumen 7.3 cm³, unos 9.09 g en PLA macizo (calculado)
- Impresión FDM: boquilla de 0.4 mm, capa de 0.16 mm, 4 paredes (provisional)
- Imprimir en negro mate: el plástico claro refleja luz y lava la imagen (provisional)
- Asientos a 45° para el espejo y el combinador (calculado)
- **Conexiones:** Armazón: 2 insertos roscados M2; Aloja: espejo, lente, aro, carro de la pantalla y combinador; Paso de cables hacia el módulo electrónico
- **Consumo:** No consume (calculado)

### Aro de la lente

Retiene la lente contra su asiento.

- **Modelo:** Diseño propio · aro_lente.stl
- **Dimensiones:** 25.0 × 25.0 × 3.35 mm (ancho × fondo × alto) (calculado)
- Volumen 0.3 cm³, unos 0.4 g en PLA macizo (calculado)
- Impresión FDM: boquilla de 0.4 mm, capa de 0.16 mm, 4 paredes (provisional)
- Diámetro exterior de 25.0 mm; lijar si entra forzado (provisional)
- **Conexiones:** Carcasa óptica: ajuste a presión
- **Consumo:** No consume (calculado)

### Carro de enfoque

Lleva la pantalla y la desliza ±2 mm para enfocar.

- **Modelo:** Diseño propio · carro_pantalla.stl
- **Dimensiones:** 4.0 × 16.8 × 15.7 mm (ancho × fondo × alto) (calculado)
- Volumen 0.5 cm³, unos 0.64 g en PLA macizo (calculado)
- Impresión FDM: boquilla de 0.4 mm, capa de 0.16 mm, 4 paredes (provisional)
- Mover 1 mm lleva la imagen de 60 cm a 90 cm (calculado)
- **Conexiones:** Pantalla: adhesivo en los bordes de la placa; Carcasa óptica: tornillo M2 en la ranura superior
- **Consumo:** No consume (calculado)

### Tapa del visor

Cierra el extremo del visor y evita que entre luz.

- **Modelo:** Diseño propio · tapa_visor.stl
- **Dimensiones:** 2.9 × 20.4 × 19.4 mm (ancho × fondo × alto) (calculado)
- Volumen 0.7 cm³, unos 0.81 g en PLA macizo (calculado)
- Impresión FDM: boquilla de 0.4 mm, capa de 0.16 mm, 4 paredes (provisional)
- **Conexiones:** Carcasa óptica: a presión
- **Consumo:** No consume (calculado)

### Caja electrónica

Protege el controlador. Lo coloca mirando al frente para no doblar el cable plano de la cámara.

- **Modelo:** Diseño propio · caja_electronica.stl
- **Dimensiones:** 22.4 × 18.0 × 25.6 mm (ancho × fondo × alto) (calculado)
- Volumen 3.1 cm³, unos 3.82 g en PLA macizo (calculado)
- Impresión FDM: boquilla de 0.4 mm, capa de 0.16 mm, 4 paredes (provisional)
- Sin ventilación forzada; medir la temperatura en la prueba E4 (provisional)
- **Conexiones:** Armazón: tornillo M2; Abertura inferior para USB-C; Paso de cables superior y posterior
- **Consumo:** No consume (calculado)

### Frente con rieles

Tapa la caja y deja pasar la cámara, el LED y el sonido.

- **Modelo:** Diseño propio · frente_electronica.stl
- **Dimensiones:** 22.4 × 5.3 × 25.6 mm (ancho × fondo × alto) (calculado)
- Volumen 1.0 cm³, unos 1.3 g en PLA macizo (calculado)
- Impresión FDM: boquilla de 0.4 mm, capa de 0.16 mm, 4 paredes (provisional)
- **Conexiones:** Caja electrónica: a presión; Rieles para la tapa de la cámara
- **Consumo:** No consume (calculado)

### Tapa física de la cámara

Bloquea la cámara con plástico: funciona aunque el software falle.

- **Modelo:** Diseño propio · tapa_camara.stl
- **Dimensiones:** 9.7 × 2.7 × 9.8 mm (ancho × fondo × alto) (calculado)
- Volumen 0.1 cm³, unos 0.17 g en PLA macizo (calculado)
- Impresión FDM: boquilla de 0.4 mm, capa de 0.16 mm, 4 paredes (provisional)
- Única protección de la cámara que no depende del firmware (calculado)
- **Conexiones:** Desliza en los rieles del frente
- **Consumo:** No consume (calculado)

### Base de controles

Aloja botones e interruptor en la patilla derecha.

- **Modelo:** Diseño propio · base_controles.stl
- **Dimensiones:** 10.2 × 44.0 × 8.6 mm (ancho × fondo × alto) (calculado)
- Volumen 1.5 cm³, unos 1.84 g en PLA macizo (calculado)
- Impresión FDM: boquilla de 0.4 mm, capa de 0.16 mm, 4 paredes (provisional)
- **Conexiones:** Patilla derecha: adhesivo epóxico o cianoacrilato; Entrada del cable de 4 hilos
- **Consumo:** No consume (calculado)

### Tapa de controles

Cierra los controles y guía los botones.

- **Modelo:** Diseño propio · tapa_controles.stl
- **Dimensiones:** 10.2 × 44.0 × 1.2 mm (ancho × fondo × alto) (calculado)
- Volumen 0.5 cm³, unos 0.6 g en PLA macizo (calculado)
- Impresión FDM: boquilla de 0.4 mm, capa de 0.16 mm, 4 paredes (provisional)
- **Conexiones:** Base de controles: a presión o adhesivo
- **Consumo:** No consume (calculado)

### Clips del cable USB

Sujetan el cable para que un tirón no llegue al conector del controlador.

- **Modelo:** Diseño propio · clip_usb.stl
- **Dimensiones:** 5.8 × 29.0 × 18.5 mm (ancho × fondo × alto) (calculado)
- Volumen 0.3 cm³, unos 0.34 g en PLA macizo (calculado)
- Impresión FDM: boquilla de 0.4 mm, capa de 0.16 mm, 4 paredes (provisional)
- Dos piezas en el mismo archivo (calculado)
- **Conexiones:** Patilla derecha: adhesivo; Cable USB-C
- **Consumo:** No consume (calculado)

### Controlador XIAO ESP32-S3 Sense

Lee los botones, captura audio e imagen con permiso, se comunica por Wi-Fi y dibuja la pantalla.

- **Modelo:** Seeed Studio XIAO ESP32-S3 Sense (SKU 113991115)
- **Dimensiones:** 21 × 17.8 × 15 mm con la placa Sense montada (visto en búsqueda) [fuente](https://wiki.seeedstudio.com/xiao_esp32s3_getting_started/)
- ESP32-S3R8, Wi-Fi 2.4 GHz y Bluetooth LE 5.0 (visto en búsqueda) [fuente](https://wiki.seeedstudio.com/xiao_esp32s3_getting_started/)
- 8 MB de PSRAM y 8 MB de flash (visto en búsqueda) [fuente](https://www.kiwi-electronics.com/en/seeed-studio-xiao-esp32s3-sense-11430)
- Asignación de pines (código oficial) [fuente](https://github.com/espressif/arduino-esp32/blob/master/variants/XIAO_ESP32S3/pins_arduino.h)
- Lógica de 3.3 V; las entradas no toleran 5 V (provisional)
- **Conexiones:** USB-C: 5 V y datos; 3V3, GND, D4 y D5: pantalla; D0, D1 y D7: controles; D3: LED de captura; Conector U.FL: antena
- **Consumo:** 5 V: 140 mA promedio y 347 mA de pico con cámara y web; 54.6 mA promedio grabando audio (visto en búsqueda) [fuente](https://wiki.seeedstudio.com/xiao_esp32s3_getting_started/)

### Placa de expansión Sense

Conecta la cámara, el micrófono digital y la ranura microSD al controlador.

- **Modelo:** Incluida con el XIAO ESP32-S3 Sense
- **Dimensiones:** 21 × 17.8 mm; grosor y posición de componentes por medir (provisional)
- La ranura microSD no se usa: este prototipo no guarda capturas (calculado)
- La microSD comparte GPIO7, 8, 9 y 21 (provisional)
- **Conexiones:** Conector placa a placa del XIAO; Cámara: conector plano; Micrófono: soldado en la placa
- **Consumo:** Incluido en el del controlador (visto en búsqueda) [fuente](https://wiki.seeedstudio.com/xiao_esp32s3_getting_started/)

### Cámara

Toma una foto fija por cada permiso. Nunca transmite video.

- **Modelo:** OV3660 en lotes recientes; OV2640 en los anteriores
- **Dimensiones:** Cuerpo de 8.5 × 8.5 mm (provisional)
- La OV2640 está descontinuada; los lotes nuevos traen la OV3660 (visto en búsqueda) [fuente](https://wiki.seeedstudio.com/ja/xiao_esp32s3_getting_started/)
- Pines de la interfaz paralela de 8 bits (código oficial) [fuente](https://github.com/espressif/arduino-esp32/blob/master/libraries/ESP32/examples/Camera/CameraWebServer/camera_pins.h)
- El firmware detecta el sensor y captura en VGA (640 × 480) JPEG (calculado)
- **Conexiones:** Conector plano de la placa Sense; Usa GPIO10 a 18, 38 a 40, 47 y 48
- **Consumo:** Pico de 347 mA a 5 V para toda la placa durante la captura (visto en búsqueda) [fuente](https://wiki.seeedstudio.com/xiao_esp32s3_getting_started/)

### Micrófono digital

Graba hasta 8 segundos por permiso, solo después de pulsar el botón A.

- **Modelo:** Micrófono PDM integrado en la placa Sense
- **Dimensiones:** 3.2 × 2.6 × 1.0 mm (provisional)
- Audio PCM de 16 kHz y 16 bits, mono (calculado)
- Reloj en GPIO42 y datos en GPIO41 (código oficial) [fuente](https://github.com/adafruit/circuitpython/blob/main/ports/espressif/boards/seeed_xiao_esp32s3_sense/pins.c)
- **Conexiones:** GPIO42: reloj PDM; GPIO41: datos PDM
- **Consumo:** 54.6 mA promedio y 86.7 mA de pico a 5 V, placa completa grabando a microSD (visto en búsqueda) [fuente](https://wiki.seeedstudio.com/xiao_esp32s3_getting_started/)

### Antena Wi-Fi flexible

Sin ella el alcance del Wi-Fi cae mucho; hay que conectarla antes de probar.

- **Modelo:** Antena incluida con el XIAO ESP32-S3
- **Dimensiones:** 22 × 7 mm en el modelo; medir la real (provisional)
- 2.4 GHz, conector U.FL (provisional)
- Mantenerla lejos de metal y del cable USB (provisional)
- **Conexiones:** Conector U.FL del controlador; Pegada por fuera de la patilla derecha
- **Consumo:** Pasiva (calculado)

### Pantalla OLED de 0.49″

Genera la imagen que el visor pone frente al ojo.

- **Modelo:** EastRising ER-OLEDM0.49-1W-I2C o equivalente con SSD1306
- **Dimensiones:** Placa de 15 × 16 mm; área activa de 11.18 × 5.58 mm (visto en búsqueda) [fuente](https://www.buydisplay.com/i2c-white-0-49-inch-oled-display-module-64x32-arduino-raspberry-pi)
- 64 × 32 píxeles, blanco, 4 renglones de 10 letras (visto en búsqueda) [fuente](https://www.buydisplay.com/i2c-white-0-49-inch-oled-display-module-64x32-arduino-raspberry-pi)
- Controlador SSD1306, I²C (visto en búsqueda) [fuente](https://www.buydisplay.com/i2c-white-0-49-inch-oled-display-module-64x32-arduino-raspberry-pi)
- Dirección 0x3C (provisional)
- La versión de Waveshare usa SSD1315 y mide distinto (visto en búsqueda) [fuente](https://www.waveshare.com/product/displays/oled/0.49inch-oled-module.htm)
- Brillo sin confirmar: decide si se lee en interiores claros (provisional)
- **Conexiones:** VCC a 3V3; GND a GND; SDA a D4 (GPIO5); SCL a D5 (GPIO6); El orden de los pines cambia según el vendedor: leer la serigrafía
- **Consumo:** Unos 15 mA a 3.3 V; medir con el patrón de prueba (provisional)

### Lente de aumento

Aleja la imagen a unos 64 cm del ojo. Sin ella nadie puede enfocar una pantalla tan cercana.

- **Modelo:** Biconvexa Ø25 mm, focal de 45 mm (tipo Google Cardboard)
- **Dimensiones:** Ø25 mm; espesor de 5.5 mm calculado (visto en búsqueda) [fuente](https://www.ebay.ca/itm/162537748583)
- Campo visual de 15.2° × 7.6° (calculado)
- El ojo puede moverse 13.5 mm a lo ancho sin perder la imagen (calculado)
- Un comprador recibió una lente de focal distinta a la anunciada: medirla (prueba O1) (visto en búsqueda) [fuente](https://www.ebay.ca/itm/162537748583)
- **Conexiones:** Asiento de la carcasa óptica; Aro de la lente
- **Consumo:** Pasiva (calculado)

### Espejo plegador

Dobla el recorrido de la luz a 45° para que el visor no sobresalga de la patilla.

- **Modelo:** Recorte de 25 × 17 mm de espejo de 1 mm
- **Dimensiones:** 25 × 17 × 1 mm (calculado)
- De la misma lámina del combinador (refleja menos), o espejo de primera superficie (mejor) (provisional)
- Un espejo común da una imagen doble tenue (provisional)
- **Conexiones:** Asiento a 45° de la carcasa óptica: adhesivo en las esquinas
- **Consumo:** Pasivo (calculado)

### Combinador semitransparente

Refleja la imagen hacia el ojo y deja ver lo que hay detrás.

- **Modelo:** Acrílico de espejo de dos vías de 1 mm, 30 % de transmisión
- **Dimensiones:** Recorte de 22 × 20 × 1 mm (calculado)
- Lámina de 12 × 12 × 0.04 pulgadas, 30 % transparente (visto en búsqueda) [fuente](https://www.ebay.com/itm/117528619764)
- Oscurece esa zona de la vista: solo pasa el 30 % de la luz (visto en búsqueda) [fuente](https://www.ebay.com/itm/117528619764)
- Lijar y redondear los bordes: queda a 3 cm del ojo (provisional)
- Alternativa de vidrio 50/50 de Edmund Optics: 169 USD (visto en búsqueda) [fuente](https://www.edmundoptics.com/p/252-x-356mm-50r50t-vis-plate-beamsplitter/53249/)
- **Conexiones:** Ranuras a 45° de la carcasa óptica
- **Consumo:** Pasivo (calculado)

### LED de captura

Avisa a las demás personas: encendido siempre que la cámara o el micrófono capturan.

- **Modelo:** LED rojo de 3 mm con resistencia de 330 Ω
- **Dimensiones:** Ø3 mm (provisional)
- Corriente de (3.3 − 2.0) / 330 = 3.9 mA (calculado)
- **Conexiones:** D3 (GPIO4) → 330 Ω → LED → GND
- **Consumo:** 3.9 mA a 3.3 V solo al capturar (calculado)

### Botón A · Sí / siguiente

Pide grabar una pregunta, acepta el permiso y avanza de página.

- **Modelo:** Pulsador táctil de 6 × 6 mm
- **Dimensiones:** 6 × 6 × 5 mm (visto en búsqueda) [fuente](https://www.walmart.com/ip/100-piece-set-Mini-Micro-Momentary-Tactile-Push-Button-Switches-Assorted-set-6x6x5mm-Suiatble-for-Circuit-Boards-DIY/16916906456)
- Resistencia pull-up interna y antirrebote de 25 ms por software (calculado)
- **Conexiones:** D0 (GPIO1) y GND
- **Consumo:** Unos 0.07 mA mientras se pulsa (calculado)

### Botón B · No / cerrar

Pide una foto, rechaza el permiso, borra la captura en curso y cierra respuestas.

- **Modelo:** Pulsador táctil de 6 × 6 mm
- **Dimensiones:** 6 × 6 × 5 mm (visto en búsqueda) [fuente](https://www.walmart.com/ip/100-piece-set-Mini-Micro-Momentary-Tactile-Push-Button-Switches-Assorted-set-6x6x5mm-Suiatble-for-Circuit-Boards-DIY/16916906456)
- Resistencia pull-up interna y antirrebote de 25 ms por software (calculado)
- **Conexiones:** D1 (GPIO2) y GND
- **Consumo:** Unos 0.07 mA mientras se pulsa (calculado)

### Interruptor de privacidad

Bloquea cámara y micrófono en el firmware. Si el cable se rompe, queda en privado.

- **Modelo:** Deslizante SPDT SS-12D00 (G3 o similar)
- **Dimensiones:** 8.8 × 3.9 mm (visto en búsqueda) [fuente](https://www.lcsc.com/product-detail/C22355741.html)
- Cerrado a GND = se permite pedir permiso; abierto = privado (calculado)
- Es un bloqueo por software: no corta la energía de la cámara (mejora para V2) (calculado)
- **Conexiones:** Común a GND; Un extremo a D7 (GPIO44); Otro extremo sin conectar
- **Consumo:** Unos 0.07 mA cuando está cerrado (calculado)

### Placa perforada de controles

Soporte donde se sueldan los botones y el interruptor.

- **Modelo:** Recorte de placa perforada de paso 2.54 mm
- **Dimensiones:** 41.2 × 7.4 × 1.6 mm (calculado)
- Cortar con sierra fina y lijar (provisional)
- **Conexiones:** 4 hilos hacia la caja electrónica: GND, A, B y privacidad
- **Consumo:** Pasiva (calculado)

### Cable de la pantalla

Lleva energía y datos I²C del controlador al OLED.

- **Modelo:** 4 hilos de silicona calibre 30 AWG
- **Dimensiones:** Unos 30 mm de recorrido; cortar a 45 mm (calculado)
- Negro GND, rojo 3V3, amarillo SCL, azul SDA (calculado)
- I²C a 400 kHz: mantenerlo corto (calculado)
- **Conexiones:** XIAO 3V3, GND, D5 y D4; OLED VCC, GND, SCL y SDA
- **Consumo:** Pasivo (calculado)

### Cable de los controles

Une los botones y el interruptor con el controlador.

- **Modelo:** 4 hilos de silicona calibre 30 AWG
- **Dimensiones:** Unos 50 mm de recorrido; cortar a 70 mm (calculado)
- Negro GND, verde A, blanco B, naranja privacidad (calculado)
- Dejar holgura en la bisagra (provisional)
- **Conexiones:** XIAO GND, D0, D1 y D7; Placa de controles
- **Consumo:** Pasivo (calculado)

### Alimentación por USB-C

Alimenta el prototipo y permite programarlo. Esta versión no lleva batería.

- **Modelo:** Cable USB-C de datos con salida a 90°, 1 m
- **Dimensiones:** 1 m; conector por medir contra la abertura de la caja (provisional)
- Debe ser de datos, no solo de carga (provisional)
- Fuente de 5 V y 1 A o más, o batería externa comercial con protección (calculado)
- Sin celdas de litio sueltas en ningún punto (calculado)
- **Conexiones:** USB-C del controlador; Computadora, cargador o batería externa comercial
- **Consumo:** Entrega: presupuesto de 0.37 A de pico a 5 V (calculado)

### Tornillería M2

Une las piezas impresas y permite desarmar sin romper.

- **Modelo:** Tornillos M2 de 4, 6 y 8 mm con 2 insertos roscados
- **Dimensiones:** M2 × 4, 6 y 8 mm; insertos de Ø3.2 mm (provisional)
- Los insertos se colocan con cautín a baja temperatura (provisional)
- **Conexiones:** 2 en el visor; 1 en la caja electrónica; 2 en las bisagras; 1 en el carro de enfoque
- **Consumo:** Pasiva (calculado)
