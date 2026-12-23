# Arquitectura

## Motores

| Motor | Dónde |
|---|---|
| Intelligence Core | `core/providers.py`, `core/personality.py`, `core/intent.py`, `core/limited.py` |
| Orchestrator | `core/orchestrator.py`: tareas, pasos, pausas, reanudación, eventos en vivo |
| Memory | `engines/memory.py` |
| Knowledge | `engines/knowledge.py`: PDF, DOCX, CSV, HTML, texto, OCR |
| Research | `engines/research.py` |
| Planning | `engines/planning.py`, `engines/agenda.py` |
| Automation | trabajos programados en `core/app.py` |
| Security | `tools/registry.py` (política), `security.py`, `net.py` |
| Cost Management | `core/costs.py` |
| Diagnostics | `engines/diagnostics.py` |
| Device Integration | `app/android/…/DeviceTools.kt`, `static/js/device.js` |
| Voice | `app/android/…/Voice.kt`, `static/js/voice.js` |
| Vision | cámara y OCR en `Images.kt`; interpretación, el modelo; OCR del servidor, Tesseract |
| Interface | `app/android/`, `static/` |

## Cómo viaja una petición

1. El cliente envía el texto, las imágenes y **qué sabe hacer ese dispositivo**.
2. El orquestador elige nivel y proveedor, reserva presupuesto y llama al modelo.
3. El modelo solo *pide* herramientas. `decide()` permite, o crea una petición de permiso y la tarea se detiene.
4. Las herramientas del servidor se ejecutan allí. Las del teléfono se envían al dispositivo que lo pidió, y solo ese puede contestar.
5. El modelo recibe el resultado real y sigue, hasta responder o tocar un límite.

Cada tarea guarda su estado en la base de datos: si espera un permiso, sobrevive a un reinicio. Si el servidor cayó mientras ejecutaba algo, no se repite: se marca como fallida y se avisa.

## Decisiones

| Decisión | Motivo |
|---|---|
| Servidor propio en vez de todo en el teléfono | Una memoria para todos tus dispositivos, y la clave de la API nunca está en el cliente |
| SQLite con FTS5 en vez de PostgreSQL y base vectorial | Un archivo, cero servicios, copias triviales. Con un modelo de embeddings configurado añade búsqueda por significado |
| SSE en vez de WebSockets | Atraviesa proxies y se reconecta con una foto completa del estado, sin perder ni repetir texto |
| Bucle propio en vez de un framework de agentes | El permiso, el presupuesto y la pausa se comprueban en cada paso |
| Sin modelo de respaldo automático de Claude cuando rechaza una petición | Podría encarecer sin avisar. El rechazo se muestra tal cual |
| `PATCH` también como `POST` con `X-HTTP-Method-Override` | El cliente HTTP de Java en escritorio no sabe enviar `PATCH` |
| `targetSdk 36` | Con 37, Android 17 bloquea la red local salvo un permiso extra, y el servidor suele estar en ella |
| Acciones con intents públicos de Android | Sin accesibilidad ni permisos especiales: el usuario ve qué app se abre |

## Seguridad

**Quién decide.** La política está en código; el modelo no puede cambiarla ni otorgarse permisos.

| Riesgo | Ejemplo | Qué pasa |
|---|---|---|
| Lectura | ver la agenda | se hace |
| Escritura | crear una tarea | se hace, reversible |
| Sensible | abrir un enlace, programar un trabajo | pide permiso, salvo que confíes en esa herramienta |
| Destructiva | borrar | **siempre** pide permiso, con botón; un «sí» hablado no basta |

**Textos de terceros.** Tras leer una web, un documento o un archivo, la tarea queda marcada: escribir pasa a necesitar permiso, y las direcciones que no vengan de ti o de una búsqueda también, para que un texto malicioso no pueda sacar datos dentro de un enlace.

**Resto:**
- Emparejado con código de un solo uso, 15 minutos y límite de intentos. Se guarda el hash del token, no el token.
- Token del teléfono cifrado con Android Keystore. En la web, cookie `HttpOnly` y `SameSite=Strict`.
- Claves de API cifradas (Fernet) y nunca devueltas por la API.
- El lector de webs no accede a tu red privada, ni siquiera con trucos de DNS o redirecciones.
- Archivos de trabajo encerrados en su carpeta. **No existe** ninguna herramienta que ejecute código o comandos.
- Registro de operaciones, exportación y borrado de tus datos.
- Lo compartido con la app desde otra se queda escrito sin enviarse.
- El micrófono solo escucha con la app en pantalla y la cámara la abre la app de cámara del sistema.

**Límites conocidos.** La base de datos no está cifrada en disco: usa cifrado de disco si te preocupa el robo del equipo. Quien tenga acceso a tu usuario del servidor tiene acceso a todo. Si usas Gemini, Claude u otro servicio en la nube, lo que escribes y los fragmentos necesarios de tu memoria llegan a ese proveedor.

## Añadir cosas

- **Una herramienta:** una clase de argumentos, una función y una línea en `tools/builtin.py` con su riesgo. Lo demás (permisos, registro, interfaz) sale solo.
- **Un proveedor:** una clase con `turn` y `probe` en `core/providers.py`.
- **Una plataforma:** la web ya funciona en Windows, macOS y Linux. Para un cliente nativo, `app/shared` compila para cualquier JVM; iOS necesitaría su versión de `BoothsClient`.
