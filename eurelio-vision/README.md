# Eurelio Vision

Los lentes inteligentes del proyecto **Eurelio**: escuchan una pregunta o toman una foto, siempre con permiso, y muestran la
respuesta frente al ojo derecho. Esta es la V1, un prototipo para probar la idea en la mesa antes de gastar.

> **Prototipo educativo y experimental. No es un dispositivo médico.** No diagnostica, no receta y no debe usarse con
> pacientes ni expedientes reales. Todo funciona con datos ficticios.

**Estado:** diseño, firmware, puente y simulador listos y probados por software. Nada se ha comprado ni fabricado. Ver
[resultados](docs/resultados.md) y [limitaciones](docs/limitaciones-y-v2.md).

## Verlo ya, desde el teléfono

Descarga [`simulador.html`](simulador.html) (en GitHub: botón de descarga) y ábrelo con Chrome. Es un solo archivo de 2.3 MB y
funciona sin internet. Tiene el modelo 3D con todas las vistas, el armado animado, el diagrama electrónico, el
dispositivo funcionando y los costos.

## Correr el puente en Android

Con [Termux](https://f-droid.org/packages/com.termux/) instalado desde F-Droid:

```bash
pkg install python git
git clone https://github.com/davidemmanuelgarciatorres/Requiem-control
cd Requiem-control/eurelio-vision
python bridge/server.py
```

Abre `http://localhost:8787`, entra a **Dispositivo** y pega el token que salió en Termux: las respuestas ya llegan del
puente real. Si estos archivos siguen en otra rama, agrega `-b nombre-de-la-rama` al `git clone`.

Cuando tengas la placa, usa `python bridge/server.py --host 0.0.0.0` y pon en el panel de las gafas la dirección de tu
teléfono, por ejemplo `http://192.168.1.50:8787`.

Vosk (voz a texto sin internet) es opcional y se probó en Linux de computadora; no comprobé que se instale en Termux:
`pip install vosk`, y luego `EURELIO_STT=vosk EURELIO_VOSK_MODEL=<carpeta del modelo> python bridge/server.py`.

## Cargar el firmware

El archivo listo está en `exports/firmware/eurelio-vision-v1.bin` y se graba en la dirección `0x0`.

- **Con una computadora prestada, una sola vez** (lo más seguro): en Chrome abre
  [esptool-js](https://espressif.github.io/esptool-js/), conecta la XIAO por USB, elige el archivo, dirección `0x0`, y
  presiona Program. Si no la detecta, mantén oprimido el botoncito BOOT de la placa (marcado B) al conectarla.
- **Desde Android:** requiere cable OTG y que tu Chrome permita puertos serie por USB. No lo he podido comprobar, así que no cuentes con ello.
- **Con PlatformIO:** `cd firmware && pio run -t upload`

Después ya no necesitas computadora: al encender sin Wi-Fi, las gafas crean la red `EV-XXXX` y muestran su clave.
Conéctate con el teléfono, abre `http://192.168.4.1` y configura todo desde ahí.

## Controles

| Control | En espera | Al pedir permiso | Capturando | Leyendo |
|---|---|---|---|---|
| **A** | Preguntar por voz | Sí | Ya terminé | Siguiente página |
| **B** | Tomar foto | No | Borrar | Cerrar |
| **B largo** | Muestra la dirección y el PIN del panel | | | |
| **Interruptor** | Privado bloquea cámara y micrófono en cualquier momento | | | |

Por voz: «tomar foto», «siguiente», «repetir», «cerrar» y «nueva pregunta».

## Qué hay en cada carpeta

| Carpeta | Contenido |
|---|---|
| `simulador.html` | Simulador listo para abrir |
| `exports/` | STL, STEP, GLB, diagrama SVG y PDF, materiales en CSV y firmware |
| `docs/` | [Materiales](docs/BOM.md), [especificaciones](docs/especificaciones.md), [arquitectura](docs/arquitectura-electronica.md), [montaje](docs/montaje.md), [pruebas](docs/pruebas.md), [resultados](docs/resultados.md), [costos](docs/costos.md), [limitaciones y V2](docs/limitaciones-y-v2.md) |
| `core/` | Lógica de pantallas y permisos en C++, compartida por las gafas y el simulador |
| `firmware/` | Programa del ESP32-S3 |
| `bridge/` | Puente en Python, sin dependencias |
| `simulator/` | Código del simulador (TypeScript y Three.js) |
| `cad/` | Modelo paramétrico y cálculo óptico |
| `data/` | Datos de piezas, conexiones y armado. De aquí sale todo lo demás |
| `tools/` | Generadores y revisión eléctrica |

Es independiente de Requiem Control: no comparte código, base de datos ni despliegue con él.
