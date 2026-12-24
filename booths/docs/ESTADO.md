# Estado de BOOTHS

Actualizado: 24-12-2026. «Comprobado» significa que se ejecutó de verdad y se vio funcionar, no solo que compila.

## A. Terminado y comprobado

| Qué | Cómo se comprobó |
|---|---|
| Servidor: conversación, herramientas, permisos, pausas, reanudación tras reinicio, cancelación, topes de gasto | 77 pruebas automáticas. Los modelos se sustituyen por un servidor falso que habla su protocolo HTTP |
| Memoria, proyectos y tareas con dependencias, agenda, recordatorios, trabajos programados, biblioteca (PDF, DOCX, CSV, HTML, OCR), copias y restauración | Las mismas pruebas |
| Defensa ante instrucciones ocultas en webs y documentos, y bloqueo de la red privada | Las mismas pruebas, con intentos de ataque |
| Web en móvil y escritorio | Prueba en Chromium real contra el servidor real |
| App Android: emparejar, conversar en directo, alarma, recordatorio, memoria, proyectos, misiones, sistemas, autorizar y rechazar un borrado, desemparejar | Prueba de la app completa contra el servidor real en Robolectric (código de Android en un PC, **no un teléfono**) |
| Alarmas, temporizadores, calendario, mapas, enlaces, apps, recordatorios locales y token cifrado | Pruebas de lo que la app pide al sistema |
| Servidor en el propio teléfono: instalar, emparejar, recuperarse de una caída, copia y reinstalar sin perder datos | Termux real en un procesador ARM de GitHub, **no en un teléfono**: falta ver cuánto lo deja vivir Android en segundo plano |
| APK de depuración | Se compila y pasa lint |
| Lectura de Crossref, arXiv y Wikipedia | Consultas reales. Wikipedia limitó varias peticiones desde la red de pruebas |

## B. Implementado, pero necesita algo tuyo para funcionar

| Qué | Qué falta |
|---|---|
| Gemini como cerebro, incluida la interpretación de fotos | Tu clave gratuita. **Solo probado contra un servidor simulado** |
| Claude, opcional | Una clave de pago. Tampoco se ha hecho una llamada real |
| Modelo local o gratuito | Ollama u otro servicio. Tampoco se ha probado con uno real |
| Búsqueda por significado | Un modelo de embeddings |
| Búsqueda en la web abierta | Un SearXNG propio |

Sin nada de esto, BOOTHS trabaja en modo limitado: órdenes frecuentes en español, no conversación abierta. La personalidad solo se nota de verdad con un modelo.

## C. Parcial

- **Nada se ha probado en un teléfono físico.** Voz, cámara, OCR en el teléfono, batería y notificaciones necesitan esa prueba.
- **Voz:** habla, escucha, manos libres y se interrumpe tocando. No se interrumpe hablando encima ni tiene palabra de activación.
- **Multiplataforma:** Windows, macOS, Linux y iPhone usan la web. No hay apps nativas para ellos.
- **Sincronización:** todos los dispositivos ven los mismos datos porque están en el servidor. Sin conexión solo suenan los recordatorios ya guardados en el teléfono.
- **App Android:** biblioteca, investigaciones, trabajos programados nuevos y ajustes avanzados se manejan desde la web.
- **Agentes:** un agente por tarea, con trabajos programados. No hay varios agentes especializados trabajando en paralelo.
- **Investigación:** comprueba que cada cita exista en la fuente, no que la fuente tenga razón. La credibilidad es una orientación por tipo de sitio.

## D. Pendiente

- Leer o enviar mensajes, correo y contactos; clima; domótica.
- Generar documentos de Office o PDF, diagramas y análisis de vídeo.
- Avisos instantáneos con la app cerrada: ahora consulta cada 15 minutos o más.
- APK firmado para actualizar sin desinstalar, y publicación en tiendas.
- Apps nativas de escritorio e iOS.

## E. Límites de las plataformas

- Android no deja que una app escuche siempre en segundo plano ni abra otras apps desde ahí. BOOTHS actúa con la app en pantalla.
- La alarma la crea la app de reloj del teléfono: BOOTHS sabe que la pidió, no que quedó puesta. En el calendario tienes que pulsar Guardar.
- Sin el permiso de alarmas exactas, los recordatorios pueden retrasarse. Algunos fabricantes también cierran apps para ahorrar batería.
- Que la voz se reconozca dentro del teléfono depende del modelo y del idioma instalado; si no, usa el servicio de Android, que puede ir por internet. En la web, Chrome envía el audio a Google.
- En iPhone, la web no puede poner alarmas ni abrir apps.

## F. Costes posibles

Gemini gratuito: 0 $. Si añades Claude u otro servicio de pago, hay topes de 0,25 $ al día y 3 $ al mes por defecto. Detalle en [COSTES.md](COSTES.md). La electricidad del equipo que haga de servidor corre de tu cuenta.

## G. Problemas conocidos

- El nivel gratuito de Gemini puede usar tus datos para mejorar productos de Google, y su cuota puede cambiar sin aviso.
- El precio de los modelos está escrito en el código: si cambia, el gasto mostrado será inexacto hasta actualizarlo.
- La base de datos no está cifrada en disco; las credenciales sí.
- El modo limitado entiende frases habituales; con otras redacciones dirá que no lo sabe.
- Wikipedia puede limitar las peticiones. BOOTHS lo dice y sigue con las demás fuentes.
- El APK ocupa unos 47 MB, casi todo por el OCR que funciona sin conexión.

## Etapas

| Etapa | Estado |
|---|---|
| 0. Auditoría y decisiones | Hecha: [ARQUITECTURA.md](ARQUITECTURA.md) |
| 1. Base | Hecha |
| 2. Asistente personal | Hecha en código; falta el teléfono físico |
| 3. Visión, investigación, documentos, planificación | Hecha; la interpretación de imágenes necesita un modelo |
| 4. Agentes | Parcial |
| 5. Multiplataforma | Parcial, con la web |
| 6. Optimización y distribución | Parcial: pruebas y APK automáticos |

**Siguiente paso recomendado:** instalar el APK en tu teléfono, probar voz, cámara y recordatorios, y conectar una clave gratuita de Gemini.
