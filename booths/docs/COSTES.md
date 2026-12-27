# Costes

Todo lo imprescindible es gratis: servidor, base de datos, app, voz de Android, OCR, búsqueda en la web, Wikipedia, Crossref y arXiv, y los minutos de GitHub Actions incluidos en tu cuenta. **También el cerebro por defecto, Gemini, mientras tu proyecto de Google no tenga facturación.** Solo cobran Claude u otro servicio de pago, si añades su clave.

## Gemini

En el nivel gratuito BOOTHS cuenta 0 $. El límite es la cuota, distinta para cada modelo: Google no publica una cifra fija. BOOTHS usa el modelo más capaz que esté disponible, deja las órdenes sueltas a uno ligero y, cuando uno se agota, sigue con otro: así aprovecha las cuotas de seis modelos. La tuya aparece en [AI Studio](https://aistudio.google.com/rate-limit). Cada mensaje gasta una petición, y una más por cada paso con herramientas. Una orden por voz con la app cerrada gasta unas tres; manejar una app, una por toque: entre cinco y veinte. Proponerte qué recordar gasta una al acabar cada plática con miga, diez al día como mucho, y solo con un modelo gratuito: si el tuyo cobra, no lo hace.

La **voz propia** (`gemini-3.8-flash-lite-tts`) y las **pláticas** (`gemini-4-live`) también son gratis en ese nivel. Google no publica la cuota de la voz; al agotarse, la misma voz sigue con otros tres modelos, y solo si fallan todos habla la del teléfono. En las pláticas el límite conocido es de 65 000 tokens por minuto: BOOTHS solo mantiene unos minutos de conversación para no pasarse.

Con facturación, las pláticas son lo más caro: cada intervención vuelve a cobrar los minutos que recuerda, a 3 $ de entrada y 12 $ de salida por millón de tokens de audio. Con los topes de fábrica se acabarían en minutos. Leer en voz alta cuesta unos 0,003 $ por cada diez segundos desde el 1-1-2027, la mitad antes.

Si activas la facturación, marca la casilla en Ajustes para que cuente en tus topes. Entonces el modo económico usa solo 3.5 Flash-Lite: 0,30 $ de entrada y 2,50 $ de salida por millón de tokens. Los más capaces cuestan 1,50 $ y 7,50 $, y lo que razonan se cobra como salida ([precios oficiales](https://aistudio.google.com/docs/pricing), 23-12-2026).

## Búsqueda en internet

BOOTHS busca con [Tavily](https://docs.tavily.com/documentation/keyless), que permite hacerlo sin registrarse hasta un límite que no publica y que es **por conexión a internet**: con datos móviles la compartes con más gente y puede estar agotado antes de que empieces. Con una clave gratuita, sin tarjeta, son [1000 búsquedas al mes](https://docs.tavily.com/guides/api-credits). Al agotarse, BOOTHS lo dice y sigue con Wikipedia. No hay forma de que te cobre: sin tarjeta, simplemente se para.

## Clima

Lo da [Open-Meteo](https://open-meteo.com/en/terms), sin clave ni registro: menos de 10 000 consultas al día, que se cuentan por conexión a internet, y **solo para uso no comercial**. Si algún día vendes BOOTHS, el clima necesita su plan de pago. Sus datos son CC BY 4.0: hay que citarlo, y BOOTHS lo cita. Con datos móviles compartes la conexión con más gente; si el límite está gastado, lo dice.

## Precios de Claude usados en el cálculo

Dólares por millón de tokens, precio de lista a 10-12-2026:

| Nivel | Modelo | Entrada | Salida |
|---|---|---|---|
| Económico | `claude-haiku-5-5` | 0,10 (0,50 si la petición supera 100 000 tokens) | 0,50 (2,50) |
| Estándar | `claude-sonnet-5-6` | 2 | 10 |
| Avanzado | `claude-opus-5-6` | 4 | 20 |

Estimación, **no medida con una cuenta real**: un mensaje corto en modo económico ronda entre 0,001 y 0,002 $, porque el carácter y las 45 herramientas suman unos 6 000–7 000 tokens por petición. La caché del proveedor abarata los pasos siguientes. Con el tope mensual de 3 $ saldrían del orden de 1 500 a 3 000 mensajes así. Las tareas largas con Sonnet u Opus cuestan muchas veces más.

Los precios viven en `server/booths/core/costs.py`. Si cambian, hay que actualizarlos ahí; un modelo sin precio conocido se cuenta como caro para que el tope no falle por abajo.

## Cómo se limita

- **Topes comprobados antes de cada llamada:** 0,25 $ al día, 3 $ al mes y 0,10 $ por tarea. Al alcanzarlos usa el modelo alternativo o el modo limitado, y te lo dice. Con 0 no gasta nada.
- **Sin bucles:** máximo 12 pasos y 5 minutos por tarea (20 pasos si el problema es difícil, 30 si maneja una app), y no se repite la misma llamada más de dos veces.
- **Sin pagos dobles:** reenviar un mensaje por un corte no lo ejecuta otra vez.
- **Menos tokens:** historial acotado, resúmenes de conversaciones largas, caché de respuestas auxiliares y fotos reducidas.
- **A la vista:** gasto del día y del mes, por modelo y en cada respuesta.

El cálculo es propio. **Manda la factura de tu proveedor:** pon también allí un límite de gasto.
