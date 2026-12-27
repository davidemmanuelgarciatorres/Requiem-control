"""Fuente de las fichas de piezas. Escribe data/components.json. Uso: python tools/make_data.py

Estado de cada dato:
  busqueda     visto el 2026-12-26 en resultados de búsqueda del sitio citado (no se pudo abrir la página completa)
  codigo       tomado del código oficial del fabricante en GitHub
  calculado    sale del modelo CAD o de las cuentas del proyecto
  provisional  estimación razonable; medir o confirmar antes de fabricar o comprar
"""

from __future__ import annotations

import json
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
GEO = json.loads((DATA / "geometry.json").read_text())
OPT = json.loads((DATA / "optics.json").read_text())
DATE = "2026-12-26"

SEEED = "https://www.seeedstudio.com/ESP32-Series-c-2580.html"
WIKI = "https://wiki.seeedstudio.com/xiao_esp32s3_getting_started/"
PINS = "https://github.com/espressif/arduino-esp32/blob/master/variants/XIAO_ESP32S3/pins_arduino.h"
CAMP = "https://github.com/espressif/arduino-esp32/blob/master/libraries/ESP32/examples/Camera/CameraWebServer/camera_pins.h"
BUYD = "https://www.buydisplay.com/i2c-white-0-49-inch-oled-display-module-64x32-arduino-raspberry-pi"
WINS = "https://www.winstar.com.tw/products/oled-module/graphic-oled-display/oled-ssd1306-i2c.html"
LENS = "https://www.ebay.ca/itm/162537748583"
SHEET = "https://www.ebay.com/itm/117528619764"
TACT = "https://www.walmart.com/ip/100-piece-set-Mini-Micro-Momentary-Tactile-Push-Button-Switches-Assorted-set-6x6x5mm-Suiatble-for-Circuit-Boards-DIY/16916906456"
SLIDE = "https://www.lcsc.com/product-detail/C22355741.html"
CABLE = "https://www.staples.com/alogic-elements-pro-right-angle-usb-c-to-usb-c-cable-1m-elpracc01-bk/product_IM101DP98"
INSERT = "https://www.walmart.com/c/kp/metric-inserts-kits"

FILAMENT = "Filamento PLA+ o PETG, 1.75 mm"
CONFIRM = "Pendiente de confirmar"


def d(value, status, url=None):
    return {"valor": value, "estado": status, **({"fuente": url} if url else {})}


def price(usd, unit, status, url=None, use=None):
    """usd: lo que cuesta el paquete que hay que comprar; use: parte del paquete que consume una unidad."""
    return {"usd": usd, "presentacion": unit, "estado": status, "uso": use or "1", "fecha": DATE,
            **({"fuente": url} if url else {})}


def printed(pid, name, function, connections, extra=(), group="Piezas impresas"):
    g = GEO[pid]
    x, y, z = g["caja_mm"]
    return {
        "id": pid, "nombre": name, "grupo": group, "funcion": function, "modelo": f"Diseño propio · {pid}.stl",
        "dimensiones": d(f"{x} × {y} × {z} mm (ancho × fondo × alto)", "calculado"),
        "especificaciones": [d(f"Volumen {g['volumen_mm3'] / 1000:.1f} cm³, unos {g['masa_pla_g']} g en PLA macizo", "calculado"),
                             d("Impresión FDM: boquilla de 0.4 mm, capa de 0.16 mm, 4 paredes", "provisional"), *extra],
        "conexiones": connections, "consumo": d("No consume", "calculado"),
        "precio": price(None, "Incluido en el filamento", "provisional"), "proveedor": "Impresión propia o servicio local",
        "disponibilidad": d("Archivo STL y STEP incluido; no se ha impreso ninguna pieza", "calculado"), "imprimible": True,
    }


PARTS = [
    printed("armazon", "Armazón frontal", "Sostiene el visor frente al ojo derecho y carga todo el conjunto. Las ranuras de la ceja permiten mover el visor ±4 mm para ajustarlo a la distancia entre pupilas.",
            ["Visor: 2 tornillos M2 por la cara posterior", "Módulo electrónico: 1 tornillo M2", "Patillas: 2 tornillos M2 verticales"],
            [d("Formas y medidas de armazón genérico (55 mm por aro)", "provisional")]),
    printed("patilla_izq", "Patilla izquierda", "Apoya el armazón en la oreja izquierda.", ["Armazón: tornillo M2 en la bisagra"], [d("Largo total de 138 mm; adaptar a cada persona", "provisional")]),
    printed("patilla_der", "Patilla derecha", "Apoya en la oreja derecha y lleva los controles, la antena y el cable USB.", ["Armazón: tornillo M2 en la bisagra", "Base de controles y clips: adhesivo"], [d("Largo total de 138 mm; adaptar a cada persona", "provisional")]),
    printed("carcasa_optica", "Carcasa óptica", "Mantiene pantalla, espejo, lente y combinador alineados. Si este ángulo se mueve, la imagen se pierde.",
            ["Armazón: 2 insertos roscados M2", "Aloja: espejo, lente, aro, carro de la pantalla y combinador", "Paso de cables hacia el módulo electrónico"],
            [d("Imprimir en negro mate: el plástico claro refleja luz y lava la imagen", "provisional"), d("Asientos a 45° para el espejo y el combinador", "calculado")]),
    printed("aro_lente", "Aro de la lente", "Retiene la lente contra su asiento.", ["Carcasa óptica: ajuste a presión"], [d("Diámetro exterior de 25.0 mm; lijar si entra forzado", "provisional")]),
    printed("carro_pantalla", "Carro de enfoque", "Lleva la pantalla y la desliza ±2 mm para enfocar.", ["Pantalla: adhesivo en los bordes de la placa", "Carcasa óptica: tornillo M2 en la ranura superior"],
            [d(f"Mover 1 mm lleva la imagen de {OPT['enfoque'][2]['imagen_virtual_mm'] / 10:.0f} cm a {OPT['enfoque'][3]['imagen_virtual_mm'] / 10:.0f} cm", "calculado")]),
    printed("tapa_visor", "Tapa del visor", "Cierra el extremo del visor y evita que entre luz.", ["Carcasa óptica: a presión"]),
    printed("caja_electronica", "Caja electrónica", "Protege el controlador. Lo coloca mirando al frente para no doblar el cable plano de la cámara.", ["Armazón: tornillo M2", "Abertura inferior para USB-C", "Paso de cables superior y posterior"],
            [d("Sin ventilación forzada; medir la temperatura en la prueba E4", "provisional")]),
    printed("frente_electronica", "Frente con rieles", "Tapa la caja y deja pasar la cámara, el LED y el sonido.", ["Caja electrónica: a presión", "Rieles para la tapa de la cámara"]),
    printed("tapa_camara", "Tapa física de la cámara", "Bloquea la cámara con plástico: funciona aunque el software falle.", ["Desliza en los rieles del frente"], [d("Única protección de la cámara que no depende del firmware", "calculado")], "Privacidad"),
    printed("base_controles", "Base de controles", "Aloja botones e interruptor en la patilla derecha.", ["Patilla derecha: adhesivo epóxico o cianoacrilato", "Entrada del cable de 4 hilos"]),
    printed("tapa_controles", "Tapa de controles", "Cierra los controles y guía los botones.", ["Base de controles: a presión o adhesivo"]),
    printed("clip_usb", "Clips del cable USB", "Sujetan el cable para que un tirón no llegue al conector del controlador.", ["Patilla derecha: adhesivo", "Cable USB-C"], [d("Dos piezas en el mismo archivo", "calculado")], "Alimentación"),
    {
        "id": "xiao", "nombre": "Controlador XIAO ESP32-S3 Sense", "grupo": "Electrónica",
        "funcion": "Lee los botones, captura audio e imagen con permiso, se comunica por Wi-Fi y dibuja la pantalla.",
        "modelo": "Seeed Studio XIAO ESP32-S3 Sense (SKU 113991115)",
        "dimensiones": d("21 × 17.8 × 15 mm con la placa Sense montada", "busqueda", WIKI),
        "especificaciones": [
            d("ESP32-S3R8, Wi-Fi 2.4 GHz y Bluetooth LE 5.0", "busqueda", WIKI),
            d("8 MB de PSRAM y 8 MB de flash", "busqueda", "https://www.kiwi-electronics.com/en/seeed-studio-xiao-esp32s3-sense-11430"),
            d("Asignación de pines", "codigo", PINS),
            d("Lógica de 3.3 V; las entradas no toleran 5 V", "provisional"),
        ],
        "conexiones": ["USB-C: 5 V y datos", "3V3, GND, D4 y D5: pantalla", "D0, D1 y D7: controles", "D3: LED de captura", "Conector U.FL: antena"],
        "consumo": d("5 V: 140 mA promedio y 347 mA de pico con cámara y web; 54.6 mA promedio grabando audio", "busqueda", WIKI),
        "precio": price(18.90, "1 placa Sense (incluye cámara, micrófono y antena)", "busqueda", SEEED),
        "proveedor": "Seeed Studio. También Newark (13.90 USD) y Mouser (18.90 USD)",
        "disponibilidad": d("Seeed la mostraba en almacén; Mouser sin existencias; Newark con entrega desde el 14-ene-2027", "busqueda", SEEED),
    },
    {
        "id": "placa_sense", "nombre": "Placa de expansión Sense", "grupo": "Electrónica",
        "funcion": "Conecta la cámara, el micrófono digital y la ranura microSD al controlador.",
        "modelo": "Incluida con el XIAO ESP32-S3 Sense",
        "dimensiones": d("21 × 17.8 mm; grosor y posición de componentes por medir", "provisional"),
        "especificaciones": [d("La ranura microSD no se usa: este prototipo no guarda capturas", "calculado"), d("La microSD comparte GPIO7, 8, 9 y 21", "provisional")],
        "conexiones": ["Conector placa a placa del XIAO", "Cámara: conector plano", "Micrófono: soldado en la placa"],
        "consumo": d("Incluido en el del controlador", "busqueda", WIKI),
        "precio": price(None, "Incluida con el controlador", "busqueda", SEEED), "proveedor": "Seeed Studio",
        "disponibilidad": d("Igual que el controlador", "busqueda", SEEED),
    },
    {
        "id": "camara", "nombre": "Cámara", "grupo": "Electrónica",
        "funcion": "Toma una foto fija por cada permiso. Nunca transmite video.",
        "modelo": "OV3660 en lotes recientes; OV2640 en los anteriores",
        "dimensiones": d("Cuerpo de 8.5 × 8.5 mm", "provisional"),
        "especificaciones": [
            d("La OV2640 está descontinuada; los lotes nuevos traen la OV3660", "busqueda", "https://wiki.seeedstudio.com/ja/xiao_esp32s3_getting_started/"),
            d("Pines de la interfaz paralela de 8 bits", "codigo", CAMP),
            d("El firmware detecta el sensor y captura en VGA (640 × 480) JPEG", "calculado"),
        ],
        "conexiones": ["Conector plano de la placa Sense", "Usa GPIO10 a 18, 38 a 40, 47 y 48"],
        "consumo": d("Pico de 347 mA a 5 V para toda la placa durante la captura", "busqueda", WIKI),
        "precio": price(None, "Incluida con el controlador", "busqueda", SEEED), "proveedor": "Seeed Studio",
        "disponibilidad": d("Igual que el controlador", "busqueda", SEEED),
    },
    {
        "id": "microfono", "nombre": "Micrófono digital", "grupo": "Electrónica",
        "funcion": "Graba hasta 8 segundos por permiso, solo después de pulsar el botón A.",
        "modelo": "Micrófono PDM integrado en la placa Sense",
        "dimensiones": d("3.2 × 2.6 × 1.0 mm", "provisional"),
        "especificaciones": [d("Audio PCM de 16 kHz y 16 bits, mono", "calculado"), d("Reloj en GPIO42 y datos en GPIO41", "codigo", "https://github.com/adafruit/circuitpython/blob/main/ports/espressif/boards/seeed_xiao_esp32s3_sense/pins.c")],
        "conexiones": ["GPIO42: reloj PDM", "GPIO41: datos PDM"],
        "consumo": d("54.6 mA promedio y 86.7 mA de pico a 5 V, placa completa grabando a microSD", "busqueda", WIKI),
        "precio": price(None, "Incluido con el controlador", "busqueda", SEEED), "proveedor": "Seeed Studio",
        "disponibilidad": d("Igual que el controlador", "busqueda", SEEED),
    },
    {
        "id": "antena", "nombre": "Antena Wi-Fi flexible", "grupo": "Electrónica",
        "funcion": "Sin ella el alcance del Wi-Fi cae mucho; hay que conectarla antes de probar.",
        "modelo": "Antena incluida con el XIAO ESP32-S3",
        "dimensiones": d("22 × 7 mm en el modelo; medir la real", "provisional"),
        "especificaciones": [d("2.4 GHz, conector U.FL", "provisional"), d("Mantenerla lejos de metal y del cable USB", "provisional")],
        "conexiones": ["Conector U.FL del controlador", "Pegada por fuera de la patilla derecha"],
        "consumo": d("Pasiva", "calculado"),
        "precio": price(None, "Incluida con el controlador (confirmar)", "provisional", SEEED), "proveedor": "Seeed Studio", "disponibilidad": d(CONFIRM, "provisional"),
    },
    {
        "id": "oled", "nombre": "Pantalla OLED de 0.49″", "grupo": "Óptica y pantalla",
        "funcion": "Genera la imagen que el visor pone frente al ojo.",
        "modelo": "EastRising ER-OLEDM0.49-1W-I2C o equivalente con SSD1306",
        "dimensiones": d("Placa de 15 × 16 mm; área activa de 11.18 × 5.58 mm", "busqueda", BUYD),
        "especificaciones": [
            d("64 × 32 píxeles, blanco, 4 renglones de 10 letras", "busqueda", BUYD), d("Controlador SSD1306, I²C", "busqueda", BUYD),
            d("Dirección 0x3C", "provisional"), d("La versión de Waveshare usa SSD1315 y mide distinto", "busqueda", "https://www.waveshare.com/product/displays/oled/0.49inch-oled-module.htm"),
            d("Brillo sin confirmar: decide si se lee en interiores claros", "provisional"),
        ],
        "conexiones": ["VCC a 3V3", "GND a GND", "SDA a D4 (GPIO5)", "SCL a D5 (GPIO6)", "El orden de los pines cambia según el vendedor: leer la serigrafía"],
        "consumo": d("Unos 15 mA a 3.3 V; medir con el patrón de prueba", "provisional"),
        "precio": price(2.65, "1 módulo", "busqueda", BUYD), "proveedor": "BuyDisplay (EastRising)",
        "disponibilidad": d(CONFIRM, "provisional", BUYD),
    },
    {
        "id": "lente", "nombre": "Lente de aumento", "grupo": "Óptica y pantalla",
        "funcion": f"Aleja la imagen a unos {OPT['imagen_virtual_al_ojo_mm'] / 10:.0f} cm del ojo. Sin ella nadie puede enfocar una pantalla tan cercana.",
        "modelo": "Biconvexa Ø25 mm, focal de 45 mm (tipo Google Cardboard)",
        "dimensiones": d("Ø25 mm; espesor de 5.5 mm calculado", "busqueda", LENS),
        "especificaciones": [
            d(f"Campo visual de {OPT['campo_visual_h_grados']}° × {OPT['campo_visual_v_grados']}°", "calculado"),
            d(f"El ojo puede moverse {OPT['caja_ocular_h_mm']} mm a lo ancho sin perder la imagen", "calculado"),
            d("Un comprador recibió una lente de focal distinta a la anunciada: medirla (prueba O1)", "busqueda", LENS),
        ],
        "conexiones": ["Asiento de la carcasa óptica", "Aro de la lente"], "consumo": d("Pasiva", "calculado"),
        "precio": price(13.99, "3 pares", "busqueda", LENS, "1 de 6"), "proveedor": "eBay (vendedor en EE. UU.)", "disponibilidad": d("Publicación vista en búsqueda, caja abierta", "busqueda", LENS),
    },
    {
        "id": "espejo", "nombre": "Espejo plegador", "grupo": "Óptica y pantalla",
        "funcion": "Dobla el recorrido de la luz a 45° para que el visor no sobresalga de la patilla.",
        "modelo": "Recorte de 25 × 17 mm de espejo de 1 mm",
        "dimensiones": d("25 × 17 × 1 mm", "calculado"),
        "especificaciones": [d("De la misma lámina del combinador (refleja menos), o espejo de primera superficie (mejor)", "provisional"), d("Un espejo común da una imagen doble tenue", "provisional")],
        "conexiones": ["Asiento a 45° de la carcasa óptica: adhesivo en las esquinas"], "consumo": d("Pasivo", "calculado"),
        "precio": price(None, "Sale de la lámina del combinador", "provisional", SHEET), "proveedor": "Igual que el combinador", "disponibilidad": d("Igual que el combinador", "busqueda", SHEET),
    },
    {
        "id": "combinador", "nombre": "Combinador semitransparente", "grupo": "Óptica y pantalla",
        "funcion": "Refleja la imagen hacia el ojo y deja ver lo que hay detrás.",
        "modelo": "Acrílico de espejo de dos vías de 1 mm, 30 % de transmisión",
        "dimensiones": d("Recorte de 22 × 20 × 1 mm", "calculado"),
        "especificaciones": [
            d("Lámina de 12 × 12 × 0.04 pulgadas, 30 % transparente", "busqueda", SHEET), d("Oscurece esa zona de la vista: solo pasa el 30 % de la luz", "busqueda", SHEET),
            d("Lijar y redondear los bordes: queda a 3 cm del ojo", "provisional"), d("Alternativa de vidrio 50/50 de Edmund Optics: 169 USD", "busqueda", "https://www.edmundoptics.com/p/252-x-356mm-50r50t-vis-plate-beamsplitter/53249/"),
        ],
        "conexiones": ["Ranuras a 45° de la carcasa óptica"], "consumo": d("Pasivo", "calculado"),
        "precio": price(24.33, "3 láminas", "busqueda", SHEET, "un recorte"), "proveedor": "eBay. En Amazon, 6 láminas por 18.39 USD con cupón",
        "disponibilidad": d("Publicación vista en búsqueda", "busqueda", SHEET),
    },
    {
        "id": "led", "nombre": "LED de captura", "grupo": "Privacidad",
        "funcion": "Avisa a las demás personas: encendido siempre que la cámara o el micrófono capturan.",
        "modelo": "LED rojo de 3 mm con resistencia de 330 Ω", "dimensiones": d("Ø3 mm", "provisional"),
        "especificaciones": [d("Corriente de (3.3 − 2.0) / 330 = 3.9 mA", "calculado")],
        "conexiones": ["D3 (GPIO4) → 330 Ω → LED → GND"], "consumo": d("3.9 mA a 3.3 V solo al capturar", "calculado"),
        "precio": price(2.00, "LED y resistencia sueltos", "provisional"), "proveedor": "Tienda local de electrónica", "disponibilidad": d(CONFIRM, "provisional"),
    },
    {
        "id": "boton_a", "nombre": "Botón A · Sí / siguiente", "grupo": "Controles",
        "funcion": "Pide grabar una pregunta, acepta el permiso y avanza de página.",
        "modelo": "Pulsador táctil de 6 × 6 mm", "dimensiones": d("6 × 6 × 5 mm", "busqueda", TACT),
        "especificaciones": [d("Resistencia pull-up interna y antirrebote de 25 ms por software", "calculado")],
        "conexiones": ["D0 (GPIO1) y GND"], "consumo": d("Unos 0.07 mA mientras se pulsa", "calculado"),
        "precio": price(8.20, "100 pulsadores", "busqueda", TACT, "2 de 100"), "proveedor": "Walmart", "disponibilidad": d("Publicación vista en búsqueda", "busqueda", TACT),
    },
    {
        "id": "boton_b", "nombre": "Botón B · No / cerrar", "grupo": "Controles",
        "funcion": "Pide una foto, rechaza el permiso, borra la captura en curso y cierra respuestas.",
        "modelo": "Pulsador táctil de 6 × 6 mm", "dimensiones": d("6 × 6 × 5 mm", "busqueda", TACT),
        "especificaciones": [d("Resistencia pull-up interna y antirrebote de 25 ms por software", "calculado")],
        "conexiones": ["D1 (GPIO2) y GND"], "consumo": d("Unos 0.07 mA mientras se pulsa", "calculado"),
        "precio": price(None, "Del mismo paquete que el botón A", "busqueda", TACT), "proveedor": "Walmart", "disponibilidad": d("Publicación vista en búsqueda", "busqueda", TACT),
    },
    {
        "id": "interruptor", "nombre": "Interruptor de privacidad", "grupo": "Privacidad",
        "funcion": "Bloquea cámara y micrófono en el firmware. Si el cable se rompe, queda en privado.",
        "modelo": "Deslizante SPDT SS-12D00 (G3 o similar)", "dimensiones": d("8.8 × 3.9 mm", "busqueda", SLIDE),
        "especificaciones": [d("Cerrado a GND = se permite pedir permiso; abierto = privado", "calculado"), d("Es un bloqueo por software: no corta la energía de la cámara (mejora para V2)", "calculado")],
        "conexiones": ["Común a GND", "Un extremo a D7 (GPIO44)", "Otro extremo sin conectar"], "consumo": d("Unos 0.07 mA cuando está cerrado", "calculado"),
        "precio": price(0.07, "1 pieza (sin envío)", "busqueda", SLIDE), "proveedor": "LCSC", "disponibilidad": d(CONFIRM, "provisional", SLIDE),
    },
    {
        "id": "placa_controles", "nombre": "Placa perforada de controles", "grupo": "Controles",
        "funcion": "Soporte donde se sueldan los botones y el interruptor.",
        "modelo": "Recorte de placa perforada de paso 2.54 mm", "dimensiones": d("41.2 × 7.4 × 1.6 mm", "calculado"),
        "especificaciones": [d("Cortar con sierra fina y lijar", "provisional")],
        "conexiones": ["4 hilos hacia la caja electrónica: GND, A, B y privacidad"], "consumo": d("Pasiva", "calculado"),
        "precio": price(3.00, "1 placa", "provisional"), "proveedor": "Tienda local de electrónica", "disponibilidad": d(CONFIRM, "provisional"),
    },
    {
        "id": "cable_pantalla", "nombre": "Cable de la pantalla", "grupo": "Cableado",
        "funcion": "Lleva energía y datos I²C del controlador al OLED.",
        "modelo": "4 hilos de silicona calibre 30 AWG", "dimensiones": d("Unos 30 mm de recorrido; cortar a 45 mm", "calculado"),
        "especificaciones": [d("Negro GND, rojo 3V3, amarillo SCL, azul SDA", "calculado"), d("I²C a 400 kHz: mantenerlo corto", "calculado")],
        "conexiones": ["XIAO 3V3, GND, D5 y D4", "OLED VCC, GND, SCL y SDA"], "consumo": d("Pasivo", "calculado"),
        "precio": price(8.00, "Surtido de hilo de silicona de 30 AWG", "provisional"), "proveedor": "Tienda local de electrónica", "disponibilidad": d(CONFIRM, "provisional"),
    },
    {
        "id": "cable_controles", "nombre": "Cable de los controles", "grupo": "Cableado",
        "funcion": "Une los botones y el interruptor con el controlador.",
        "modelo": "4 hilos de silicona calibre 30 AWG", "dimensiones": d("Unos 50 mm de recorrido; cortar a 70 mm", "calculado"),
        "especificaciones": [d("Negro GND, verde A, blanco B, naranja privacidad", "calculado"), d("Dejar holgura en la bisagra", "provisional")],
        "conexiones": ["XIAO GND, D0, D1 y D7", "Placa de controles"], "consumo": d("Pasivo", "calculado"),
        "precio": price(None, "Del mismo surtido de hilo", "provisional"), "proveedor": "Tienda local de electrónica", "disponibilidad": d(CONFIRM, "provisional"),
    },
    {
        "id": "cable_usb", "nombre": "Alimentación por USB-C", "grupo": "Alimentación",
        "funcion": "Alimenta el prototipo y permite programarlo. Esta versión no lleva batería.",
        "modelo": "Cable USB-C de datos con salida a 90°, 1 m", "dimensiones": d("1 m; conector por medir contra la abertura de la caja", "provisional"),
        "especificaciones": [d("Debe ser de datos, no solo de carga", "provisional"), d("Fuente de 5 V y 1 A o más, o batería externa comercial con protección", "calculado"), d("Sin celdas de litio sueltas en ningún punto", "calculado")],
        "conexiones": ["USB-C del controlador", "Computadora, cargador o batería externa comercial"], "consumo": d("Entrega: presupuesto de 0.37 A de pico a 5 V", "calculado"),
        "precio": price(14.99, "1 cable", "busqueda", CABLE), "proveedor": "Staples", "disponibilidad": d("Publicación vista en búsqueda", "busqueda", CABLE),
    },
    {
        "id": "tornillos", "nombre": "Tornillería M2", "grupo": "Fijación",
        "funcion": "Une las piezas impresas y permite desarmar sin romper.",
        "modelo": "Tornillos M2 de 4, 6 y 8 mm con 2 insertos roscados", "dimensiones": d("M2 × 4, 6 y 8 mm; insertos de Ø3.2 mm", "provisional"),
        "especificaciones": [d("Los insertos se colocan con cautín a baja temperatura", "provisional")],
        "conexiones": ["2 en el visor", "1 en la caja electrónica", "2 en las bisagras", "1 en el carro de enfoque"], "consumo": d("Pasiva", "calculado"),
        "precio": price(15.14, "350 insertos surtidos (confirmar que incluya M2 y tornillos)", "busqueda", INSERT, "2 insertos"), "proveedor": "Walmart", "disponibilidad": d("Publicación vista en búsqueda", "busqueda", INSERT),
    },
]

EXTRA = [
    {"nombre": FILAMENT, "precio": price(20.00, "1 kg", "provisional", None, f"{sum(g.get('masa_pla_g', 0) for g in GEO.values()):.0f} g más soportes"), "proveedor": "Tienda local"},
]

ALTERNATIVES = [
    {"nombre": "ESP32-CAM (AI-Thinker)", "precio_usd": "8 a 15", "veredicto": "Descartada", "razon": "Más barata, pero sin micrófono ni USB en la versión clásica, y con casi todos los pines ocupados. Además el modelo original aparece descontinuado.", "fuente": "https://microcontrollerslab.com/best-esp32-cam-kits-camera-wi-fi-ai-projects/"},
    {"nombre": "Placas ESP32-S3 CAM genéricas (N16R8)", "precio_usd": "pendiente", "veredicto": "Plan B de mesa", "razon": "Misma familia de chip, pero más grandes y sin micrófono; habría que añadir uno I²S y rehacer la carcasa.", "fuente": "https://www.ebay.com/itm/396269077614"},
    {"nombre": "Freenove ESP32-S3 CAM", "precio_usd": "46.99", "veredicto": "Descartada", "razon": "Más cara que la XIAO en la publicación encontrada y el micrófono no se menciona.", "fuente": "https://www.newegg.com/p/3C6-05VP-01BN6"},
    {"nombre": "LILYGO T-Glass", "precio_usd": "54.63 a 73.59", "veredicto": "Alternativa si la óptica casera falla", "razon": "Trae prisma, pantalla a color, micrófono y ESP32-S3 resueltos, pero no se encontró que tenga cámara, y solo tiene 2 MB de PSRAM.", "fuente": "https://lilygo.cc/en-us/products/t-glass"},
    {"nombre": "OLED de 0.96″ (128 × 64)", "precio_usd": "pendiente", "veredicto": "Solo para la mesa", "razon": "Más texto, pero el área activa es casi el doble de ancha: exige una lente y un visor mucho más grandes.", "fuente": None},
]

if __name__ == "__main__":
    ids = {p["id"] for p in PARTS}
    assert ids == set(GEO), ids ^ set(GEO)
    out = {"proyecto": "Eurelio", "producto": "Eurelio Vision V1", "fecha_precios": DATE, "moneda": "USD",
           "aviso": "Precios vistos en resultados de búsqueda, sin envío ni impuestos. Confirmar en la tienda antes de pagar.",
           "piezas": PARTS, "extra": EXTRA, "alternativas": ALTERNATIVES}
    (DATA / "components.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print(len(PARTS), "piezas")
