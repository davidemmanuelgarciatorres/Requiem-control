# Arquitectura

## Motores

| Motor | Dónde |
|---|---|
| Intelligence Core | `core/providers.py`, `core/personality.py`, `core/intent.py`, `core/limited.py` |
| Orchestrator | `core/orchestrator.py`: tareas, pasos, pausas, reanudación, eventos en vivo |
| Memory | `engines/memory.py` |
| Knowledge | `engines/knowledge.py`: PDF, DOCX, CSV, HTML, texto, OCR |
| Research | `engines/research.py` |
| Clima | `engines/weather.py` |
| Planning | `engines/planning.py`, `engines/agenda.py` |
| Automation | trabajos programados en `core/app.py` |
| Security | `tools/registry.py` (política), `security.py`, `net.py` |
| Cost Management | `core/costs.py` |
| Diagnostics | `engines/diagnostics.py` |
| Device Integration | `app/android/…/DeviceTools.kt`, `Media.kt`, `Hands.kt`, `static/js/device.js` |
| Voice | `app/android/…/Voice.kt`, `Player.kt`, `Wake.kt`, `static/js/voice.js`; pláticas en `core/live.py` y `Talk.kt` |
| Vision | cámara y OCR en `Images.kt`; interpretación, el modelo; OCR del servidor, Tesseract |
| Interface | `app/android/`, `static/` |

## Cómo viaja una petición

1. El cliente envía el texto, las imágenes y **qué sabe hacer ese dispositivo**.
2. El orquestador elige nivel, modelo y cuánto razonar, reserva presupuesto y llama al modelo. Si falla, sigue otro.
3. El modelo solo *pide* herramientas. `decide()` permite, o crea una petición de permiso y la tarea se detiene.
4. Las herramientas del servidor se ejecutan allí. Las del teléfono se envían al dispositivo que lo pidió, y solo ese puede contestar.
5. El modelo recibe el resultado real y sigue, hasta responder o tocar un límite.

Cada tarea guarda su estado en la base de datos: si espera un permiso, sobrevive a un reinicio. Si el servidor cayó mientras ejecutaba algo, no se repite: se marca como fallida y se avisa.

## Pláticas en vivo

```
micrófono ─ 16 kHz ─► app ─ WebSocket ─► servidor ─ WebSocket ─► Gemini en vivo
altavoz  ◄─ 24 kHz ─  app ◄─────────────  servidor ◄────────────  voz, avisos y herramientas
```

El servidor hace de puente: la clave no sale de él y él decide las herramientas. Gemini recibe todo el sonido y elige cuándo contestar; el nivel que marcó el usuario va en sus instrucciones. Google corta cada conexión a la hora más o menos: el servidor reconecta donde iba. La sesión acaba si alguien lo pide, tras 15 minutos sin voces, a las tres horas o al agotarse la cuota.

## Decisiones

| Decisión | Motivo |
|---|---|
| Servidor propio en vez de todo en el teléfono | Una memoria para todos tus dispositivos, y la clave de la API nunca está en el cliente |
| SQLite con FTS5 en vez de PostgreSQL y base vectorial | Un archivo, cero servicios, copias triviales. Con un modelo de embeddings configurado añade búsqueda por significado |
| SSE en vez de WebSockets | Atraviesa proxies y se reconecta con una foto completa del estado, sin perder ni repetir texto |
| WebSocket solo para las pláticas | Es audio continuo en los dos sentidos; lo demás sigue en SSE |
| `gemini-4-live` | Gratis y sin tope diario publicado. `gemini-live-1` solo deja 20 sesiones al día; `gemini-live-duplex-1` está pensado para inglés |
| El modelo más capaz primero y varios de reserva (`core/models.py`) | En el nivel gratuito cada modelo tiene su cuota. Esperar a que vuelva uno hacía esperar al usuario; cambiar, no. Con facturación no sube solo de precio |
| Al cambiar de modelo, lo hecho se cuenta como texto | Las llamadas a herramientas llevan una firma que solo entiende el modelo que las hizo |
| «Pausa», «siguiente» y similares no pasan por ningún modelo; en las órdenes sueltas contesta el teléfono | No hay nada que pensar, y la segunda vuelta al modelo doblaba la espera |
| Tavily para buscar en la web | Es gratis, también sin cuenta aunque con un límite por conexión. La búsqueda de Google dentro de Gemini se cobra; un SearXNG exige otro servidor |
| `gemini-4-live` también como última voz de reserva | Está hecho para conversar: se comprueba con la transcripción que lea el texto y no lo conteste, antes de que suene nada |
| Callar el micrófono mientras BOOTHS habla | Si no, se oiría a sí mismo y se contestaría |
| Bucle propio en vez de un framework de agentes | El permiso, el presupuesto y la pausa se comprueban en cada paso |
| Sin modelo de respaldo automático de Claude cuando rechaza una petición | Podría encarecer sin avisar. El rechazo se muestra tal cual |
| `PATCH` también como `POST` con `X-HTTP-Method-Override` | El cliente HTTP de Java en escritorio no sabe enviar `PATCH` |
| `targetSdk 36` | Con 37, Android 17 bloquea la red local salvo un permiso extra, y el servidor suele estar en ella |
| Acciones con intents públicos de Android siempre que se puede | El usuario ve qué app se abre. La accesibilidad queda para lo que no tiene otra vía |
| Vosk en el teléfono para oír el nombre | Gratis, sin cuentas y sin mandar audio. No conoce la palabra «Booths»: se buscan las que suenan casi igual entre unas 250 corrientes |
| Música por `MediaBrowser` y `MediaSession` | Es lo que usa Android Auto: la app suena sin salir en pantalla |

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
- **Búsquedas.** Lo que se busca llega a Tavily. El modelo tiene orden de no poner datos personales, pero es una instrucción, no una garantía. Si una página no se deja leer desde aquí, se le pide a Tavily solo cuando fue su buscador quien la encontró: tus enlaces no salen.
- Archivos de trabajo encerrados en su carpeta. **No existe** ninguna herramienta que ejecute código o comandos.
- Registro de operaciones, exportación y borrado de tus datos.
- Lo compartido con la app desde otra se queda escrito sin enviarse.
- **Oído.** Apagado de fábrica. Si lo activas, hay una notificación fija con «Dejar de escuchar». Hasta oír el nombre el sonido se analiza en memoria, sin guardarse ni salir del teléfono; después, esa frase va a Gemini para pasarla a texto y el servidor no la guarda.
- **Pláticas.** Empiezan cuando el usuario las abre; la primera vez, tras leer adónde va el sonido. BOOTHS avisa en voz alta al entrar, y no se puede quitar: los demás tienen que saberlo. Notificación fija con «Callar» y «Salir». Ni el audio ni lo dicho se guardan. Como puede hablar cualquiera, solo hay búsqueda, cálculo y recordatorios. Tiene orden de no contar cosas de su usuario delante de otros, pero eso es una instrucción al modelo, no una garantía.
- **Perfil.** Texto del usuario que orienta el trato. Los permisos los decide el código, diga lo que diga el perfil.
- **Teléfono bloqueado.** Puede hablarle cualquiera: el servidor quita las herramientas que leen o cambian tus datos y no incluye tu perfil, tu memoria ni la conversación anterior. Los permisos no se dan de viva voz.
- **Otras apps.** Solo las que marques, comprobado en el teléfono antes de leer nada. Bancos, pagos, contraseñas, ajustes, Play Store y Termux están excluidos siempre. Los botones que envían, publican, compran, llaman, siguen o borran pasan por una herramienta que pide permiso, y el texto debe coincidir con el que viste. Se reconocen por su nombre, en español e inglés: es una barrera, no una garantía. Lo leído en pantalla cuenta como texto de terceros.
- **Accesibilidad apagada.** Si Android la quita, BOOTHS avisa una vez y explica cómo evitarlo. No la vuelve a encender ni se hace pasar por una herramienta de accesibilidad: ese permiso es del usuario.
- **Lo que aprende de ti.** Cuando una plática lleva diez minutos parada, un modelo sin coste busca qué convendría recordar. Solo propone: queda pendiente en Memoria y no se usa hasta que lo apruebas. El código descarta lo que no venga con una cita que escribiste de verdad y lo que parezca una clave o un número de cuenta. No revisa lo dicho con el teléfono bloqueado ni lo que contestó otro modelo, y hace diez revisiones al día como mucho.
- **Lo ya hablado.** Se busca en el servidor, sin gastar, y se añade solo si coincide el tema. Si en aquella tarea se leyeron páginas de internet, vuelve lo que dijiste tú y no la respuesta: así un texto malicioso no pasa de una conversación a otra. Lo que hablaste con tu modelo propio tampoco vuelve si puede contestar uno en la nube.
- **Clima.** Open-Meteo recibe el nombre de la ciudad y sus coordenadas, nada más. Si no dices cuál, se usa la de tu perfil («Vivo en…»), salvo con el teléfono bloqueado: ahí hay que decirla.
- **Dormir desde Termux.** `booths parar` abre `Power`, una pantalla exportada que duerme la app. Cualquier app podría abrirla, así que solo obedece si el servidor vive en este teléfono y rechaza la conexión. Despierta al volver a hablar con su servidor, nunca antes.
- **Acceso a notificaciones.** Android lo exige para manejar la música de otras apps. El código no lee ninguna.
- La cámara no se activa sola: la abre la app de cámara del sistema.

**Límites conocidos.** La base de datos no está cifrada en disco: usa cifrado de disco si te preocupa el robo del equipo. Quien tenga acceso a tu usuario del servidor tiene acceso a todo. Si usas Gemini, Claude u otro servicio en la nube, lo que escribes y los fragmentos necesarios de tu memoria llegan a ese proveedor.

## Añadir cosas

- **Una herramienta:** una clase de argumentos, una función y una línea en `tools/builtin.py` con su riesgo. Lo demás (permisos, registro, interfaz) sale solo.
- **Un proveedor:** una clase con `turn` y `probe` en `core/providers.py`.
- **Una plataforma:** la web ya funciona en Windows, macOS y Linux. Para un cliente nativo, `app/shared` compila para cualquier JVM; iOS necesitaría su versión de `BoothsClient`.
