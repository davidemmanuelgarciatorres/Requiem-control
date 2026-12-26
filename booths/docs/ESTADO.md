# Estado de BOOTHS

Actualizado: 26-12-2026. «Comprobado» significa que se ejecutó de verdad y se vio funcionar, no solo que compila.

## A. Terminado y comprobado

| Qué | Cómo se comprobó |
|---|---|
| Servidor: conversación, herramientas, permisos, pausas, reanudación tras reinicio, cancelación, topes de gasto | 166 pruebas automáticas. Los modelos se sustituyen por un servidor falso que habla su protocolo HTTP |
| Memoria, proyectos y tareas con dependencias, agenda, recordatorios, trabajos programados, biblioteca (PDF, DOCX, CSV, HTML, OCR), copias y restauración | Las mismas pruebas |
| Cambio de modelo cuando uno se agota, se satura o tarda, a mitad de tarea y sin repetir lo hecho; más razonamiento cuanto más difícil es lo que pides | Las mismas pruebas, con un Gemini de mentira que se agota a propósito. **No se ha medido la mejora con Gemini de verdad** |
| Aviso cuando Android apaga «Usar apps por ti» | Robolectric. Falta verlo en un Xiaomi |
| Defensa ante instrucciones ocultas en webs y documentos, y bloqueo de la red privada | Las mismas pruebas, con intentos de ataque |
| Web en móvil y escritorio | Prueba en Chromium real contra el servidor real |
| App Android: emparejar, conversar en directo, alarma, recordatorio, memoria, proyectos, misiones, sistemas, autorizar y rechazar un borrado, desemparejar | Prueba de la app completa contra el servidor real en Robolectric (código de Android en un PC, **no un teléfono**) |
| Alarmas, temporizadores, calendario, mapas, enlaces, apps, recordatorios locales y token cifrado | Pruebas de lo que la app pide al sistema |
| Servidor en el propio teléfono: instalar, emparejar, recuperarse de una caída, copia y reinstalar sin perder datos | Termux real en un procesador ARM de GitHub, **no en un teléfono**: falta ver cuánto lo deja vivir Android en segundo plano |
| Oír «Booths» con la app cerrada y la pantalla apagada, y poner una canción sin abrir la app de música | Emulador con Android 15: micrófono de fondo, servidor real sin IA y **una app de música de mentira**. La voz es una grabación sintética |
| Manejar una app: abrirla, buscar, tocar, desplazarse, y negarse a enviar sin permiso | El mismo emulador, con la app de mentira |
| Entrar en una plática, avisar en voz alta, oír, contestar por el altavoz sin que lo llamen y salir | El mismo emulador, con la pantalla apagada y **un Gemini de mentira** que habla el protocolo publicado por Google y contesta con un pitido. Falta oírlo opinar de verdad |
| `booths parar` duerme la app y `booths` la despierta: micrófono, avisos y vista de la pantalla, con el permiso conservado | El mismo emulador, con las mismas órdenes que da Termux. En Termux real solo se ha visto que las da: **falta verlo todo junto en un teléfono** |
| Lo ya hablado vuelve cuando viene al caso, y propone qué recordar sin usarlo hasta que lo apruebas | Las pruebas del servidor, con respuestas de modelo escritas a mano. **Falta ver con Gemini de verdad si acierta en lo que propone y cuánto mejora el trato** |
| Encuentra la plática que toca con frases cortas, como «ya me postulé a la beca» | Tres grupos de pláticas inventadas. Con el último, que no se usó para ajustarlo: 15 de 15, y antes 7 de 15. De 13 preguntas sin relación, una trajo algo que no venía al caso |
| El clima: elegir la ciudad | Consultas reales a Open-Meteo con 50 ciudades de México y 11 de fuera |
| El clima: temperatura y lluvia | Respuestas como las que documenta Open-Meteo. **El pronóstico real no se ha visto:** desde aquí contestó que esta conexión ya había gastado su límite del día |
| Tu perfil: llega al modelo, no con el teléfono bloqueado, y no da permisos | Las pruebas del servidor y de la app |
| Acierto del oído | Ocho voces sintéticas en silencio: 128 de 128 llamadas y ninguna falsa en 160 frases. Con ruido fuerte falló en torno a la mitad. Palabras muy parecidas al principio («busto», «buzón») pueden despertarlo |
| APK de depuración | Se compila y pasa lint |
| Lectura de Crossref, arXiv y Wikipedia | Consultas reales. Wikipedia limitó varias peticiones desde la red de pruebas |

## B. Implementado, pero necesita algo tuyo para funcionar

| Qué | Qué falta |
|---|---|
| Gemini como cerebro | Tu clave gratuita. Aquí solo se prueba contra un servidor simulado; el usuario lo usó en su teléfono y dijo que iba bien |
| Pasar tu voz a texto con Gemini, y que Gemini maneje apps paso a paso | Tu clave gratuita. **Solo probado contra un servidor simulado** |
| Voz propia, sus tres reservas y pláticas en vivo | Tu clave gratuita. **No se ha probado con Gemini de verdad:** falta comprobar cómo suena cada voz, cuánto tarda en contestar, si acierta cuándo callar y cuánto dura la cuota |
| Música en Trebel, Spotify, YouTube Music y demás | Activar el permiso en Sistemas. **No probado con ninguna app real:** cada una decide si deja que otra le pida canciones |
| Claude, opcional | Una clave de pago. Tampoco se ha hecho una llamada real |
| Modelo local o gratuito | Ollama u otro servicio. Tampoco se ha probado con uno real |
| Búsqueda en toda la web (Tavily) | Mejor con una clave gratuita. Sin ella, el servicio real contestó aquí que esta conexión ya había llegado a su límite: **no se ha visto todavía una búsqueda real con resultados**, solo contra un servidor simulado |
| Búsqueda por significado | Un modelo de embeddings |

Sin nada de esto, BOOTHS trabaja en modo limitado: órdenes frecuentes en español, no conversación abierta. La personalidad solo se nota de verdad con un modelo.

## C. Parcial

- **Las pruebas automáticas no usan un teléfono físico.** El oído, la música, el uso de apps, la cámara y la batería necesitan esa prueba.
- **Voz:** habla, escucha, manos libres y se interrumpe tocando. Se le llama por su nombre si activas «Escuchar siempre».
- **Pláticas:** mientras BOOTHS habla no oye a los demás, salvo su nombre si bajaste el oído. No distingue quién habla. Solo busca en internet, calcula y apunta recordatorios: para poner música o usar apps hay que sacarlo antes. Recuerda unos minutos de lo dicho, no la reunión entera, y al salir no guarda resumen.
- **Multiplataforma:** Windows, macOS, Linux y iPhone usan la web. No hay apps nativas para ellos.
- **Sincronización:** todos los dispositivos ven los mismos datos porque están en el servidor. Sin conexión solo suenan los recordatorios ya guardados en el teléfono.
- **App Android:** biblioteca, investigaciones, trabajos programados nuevos y ajustes avanzados se manejan desde la web.
- **Agentes:** un agente por tarea, con trabajos programados. No hay varios agentes especializados trabajando en paralelo.
- **Investigación:** comprueba que cada cita exista en la fuente, no que la fuente tenga razón. La credibilidad es una orientación por tipo de sitio.

## D. Pendiente

- Leer o enviar mensajes, correo y contactos; domótica.
- Generar documentos de Office o PDF, diagramas y análisis de vídeo.
- Avisos instantáneos con la app cerrada: ahora consulta cada 15 minutos o más.
- APK firmado para actualizar sin desinstalar, y publicación en tiendas.
- Apps nativas de escritorio e iOS.

## E. Límites de las plataformas

- BOOTHS no escucha pláticas todo el día: hay que meterlo en cada una. Lo que oye va a Google, los demás tienen derecho a saberlo y la cuota no daría.
- Un teléfono **apagado del todo** no puede oír nada. Con la pantalla apagada o bloqueado, sí.
- Tras reiniciar hay que abrir BOOTHS una vez: desde Android 14 ninguna app puede encender el micrófono sola.
- Mientras otra app usa el micrófono, como en una llamada, BOOTHS no oye.
- Poner música sin abrir la app depende de esa app. Si no lo admite, BOOTHS lo dice y ofrece abrirla.
- Con contraseña, huella o patrón, manejar una app en pantalla exige que la desbloquees tú. BOOTHS no puede saltárselo.
- YouTube solo suena con la pantalla apagada si pagas Premium.
- Android apaga la accesibilidad de cualquier app que se cierre a la fuerza, y algunos fabricantes, Xiaomi entre ellos, cierran apps así para ahorrar batería. Desde Android 17, la Protección avanzada se la quita a las apps que no son de accesibilidad. BOOTHS avisa y dice cómo evitarlo; encenderla de nuevo solo puede hacerlo el usuario.
- Algunas apps no dejan leer su contenido, y las que cambian de diseño pueden despistar a BOOTHS.
- La alarma la crea la app de reloj del teléfono: BOOTHS sabe que la pidió, no que quedó puesta. En el calendario tienes que pulsar Guardar.
- Sin el permiso de alarmas exactas, los recordatorios pueden retrasarse. Algunos fabricantes también cierran apps para ahorrar batería.
- Que la voz se reconozca dentro del teléfono depende del modelo y del idioma instalado; si no, usa el servicio de Android, que puede ir por internet. En la web, Chrome envía el audio a Google.
- En iPhone, la web no puede poner alarmas ni abrir apps.

## F. Costes posibles

Gemini gratuito: 0 $. Si añades Claude u otro servicio de pago, hay topes de 0,25 $ al día y 3 $ al mes por defecto. Detalle en [COSTES.md](COSTES.md). La electricidad del equipo que haga de servidor corre de tu cuenta.

## G. Problemas conocidos

- El nivel gratuito de Gemini puede usar tus datos para mejorar productos de Google, y su cuota puede cambiar sin aviso.
- Google exige tener 18 años o más para usar su API, y pide no enviar información personal ni confidencial en el nivel gratuito ([condiciones](https://aistudio.google.com/docs/terms)).
- El precio de los modelos está escrito en el código: si cambia, el gasto mostrado será inexacto hasta actualizarlo.
- La base de datos no está cifrada en disco; las credenciales sí.
- El modo limitado entiende frases habituales; con otras redacciones dirá que no lo sabe.
- Wikipedia y Tavily pueden limitar las peticiones. BOOTHS lo dice y sigue con las demás fuentes.
- Los modelos más capaces de Gemini tienen cuota gratuita, pero Google no publica cuánta. Cuando se acaba, BOOTHS sigue con otro más sencillo y se nota en las respuestas difíciles.
- El APK ocupa unos 77 MB por el OCR y el oído, que funcionan sin conexión. El modelo de voz son 39 MB más, que se bajan al activarlo.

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

**Siguiente paso recomendado:** usar unos días en tu teléfono las respuestas, la voz y el permiso de apps, y contar qué falla. Si vuelve la voz del teléfono, **Sistemas → Comprobar todo** dice por qué.
