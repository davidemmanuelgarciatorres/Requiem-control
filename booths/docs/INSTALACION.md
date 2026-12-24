# Instalación

¿Solo tienes el teléfono? Sigue [SOLO_TELEFONO.md](SOLO_TELEFONO.md).

## 1. El servidor

Necesitas un equipo que se quede encendido: un PC, un portátil viejo o una Raspberry Pi de 64 bits. Los datos se guardan ahí, en `~/.booths`.

```bash
cd booths/server
python -m venv .venv && source .venv/bin/activate     # en Windows: .venv\Scripts\activate
pip install .
booths serve
```

Opcional, para leer texto de imágenes y PDF escaneados en el servidor: `sudo apt install tesseract-ocr tesseract-ocr-spa`.

**Con Docker:**

```bash
docker build -t booths booths/server
docker run -d --name booths --restart unless-stopped -p 127.0.0.1:8765:8765 -v booths:/data booths
docker exec booths booths pair      # código para emparejar
```

## 2. Llegar desde el teléfono

El servidor solo escucha en su propio equipo hasta que tú lo cambies.

| Opción | Cómo | Cifrado |
|---|---|---|
| **Tailscale** (recomendada, plan personal gratuito) | Instálalo en el equipo y en el teléfono. `booths serve --host 0.0.0.0` y usa la IP `100.x.y.z:8765` | Sí, lo cifra Tailscale. Funciona fuera de casa |
| Misma wifi | `booths serve --host 0.0.0.0` y usa la IP local, p. ej. `192.168.1.20:8765` | No. Solo en una red de confianza |
| HTTPS propio | Un proxy como Caddy delante y `BOOTHS_SECURE_COOKIE=true` | Sí |

No abras el puerto 8765 en el router. La app rechaza direcciones `http://` que no sean de una red privada.

En el navegador del teléfono, el micrófono, las notificaciones y la instalación como app exigen HTTPS. `tailscale serve 8765` te da una dirección `https://…ts.net`. La app Android no tiene esa limitación.

## 3. La app Android (8.0 o posterior)

**Descargar el APK desde GitHub, también desde el propio teléfono:** repositorio → **Actions** → **BOOTHS** → última ejecución en verde → **Artifacts** → `booths-apk`. Descomprime e instala; Android pedirá permitir la instalación desde esa app. GitHub guarda cada APK 30 días.

Cada ejecución firma con una clave de depuración distinta, así que para actualizar hay que desinstalar la anterior y volver a emparejar. No se pierde nada: los datos están en el servidor.

**Compilarlo tú:** con el SDK de Android instalado y `ANDROID_HOME` definido:

```bash
cd booths/app && ./gradlew :android:assembleDebug
```

Al abrirla escribe la dirección y el código (`booths pair` crea otro). Después, en **Sistemas → Este teléfono**, activa las notificaciones y las alarmas exactas.

## 4. Darle un cerebro

**Gemini, gratis y por defecto.** Entra en [aistudio.google.com/apikey](https://aistudio.google.com/apikey) con tu cuenta de Google, crea una clave y pégala en **Ajustes → Cerebro** (web) o en **Sistemas → Cerebro** (app). No actives la facturación en ese proyecto y no podrá cobrarte.

Antes de usarlo:
- En el nivel gratuito, Google puede usar lo que envías para mejorar sus productos, puede leerlo una persona, y sus [condiciones](https://aistudio.google.com/docs/terms) piden no enviar información personal, confidencial ni delicada. Exigen también ser mayor de edad. BOOTHS envía tus mensajes, fotos y los recuerdos y fragmentos de documentos que hagan falta.
- Tiene cuota por minuto y por día. Si un modelo la agota o está saturado, BOOTHS sigue con otro sin hacerte esperar; si se agotan todos, lo dice y pasa a la reserva o al modo limitado.
- En el Espacio Económico Europeo, Suiza y Reino Unido, Google exige el servicio de pago para ofrecer la app a usuarios.
- Viene en automático: el modelo más capaz que tu cuota permita, y uno ligero para órdenes sueltas. Puedes fijar uno en **Ajustes → Modelo de Gemini**. El 2.5 Flash-Lite Google solo lo abre a quien ya usaba modelos 2.5.

**Buscar en internet** funciona sin configurar nada, con Tavily y Wikipedia. Tavily recibe lo que se busca. Sin registro limita cada conexión a internet, así que conviene poner clave: una gratuita de [tavily.com](https://app.tavily.com) da 1000 búsquedas al mes, sin tarjeta: pégala en **Ajustes → Búsqueda en internet** (web) o en **Sistemas** (app).

**Claude, de pago.** Crea una clave en platform.claude.com y pégala en Ajustes. Se paga por uso; la suscripción a Claude.ai **no** incluye la API. Se guarda cifrada en tu servidor y nunca vuelve a la app. Antes de nada, mira los topes en [COSTES.md](COSTES.md).

**Ollama, gratis y privado.** Instálalo en el equipo del servidor, descarga un modelo que admita herramientas y ponlo en *Ajustes → Modelo propio* con la dirección `http://localhost:11434/v1`. Necesita un equipo con suficiente memoria. Para usarlo como principal, elige «Mi modelo propio» en *Quién responde*.

**Niveles gratuitos en la nube.** Sirve cualquier servicio compatible con `/chat/completions`. Lee sus condiciones: a menudo pueden usar lo que envías y sus límites cambian.

## 5. Copias y otros dispositivos

```bash
booths backup                 # copia inmediata; además hay una automática cada día
booths restore archivo.db     # con el servidor parado; guarda antes el estado actual
booths pair                   # código nuevo para otro dispositivo
```

Las copias están en `~/.booths/backups`. Contienen tus datos sin cifrar y tus claves cifradas; `master.key` abre esas claves, así que no los guardes juntos en un sitio ajeno. En **Ajustes** puedes ver y revocar dispositivos.

## Variables de entorno

| Variable | Por defecto | Para qué |
|---|---|---|
| `BOOTHS_DATA_DIR` | `~/.booths` | Dónde se guarda todo |
| `BOOTHS_HOST`, `BOOTHS_PORT` | `127.0.0.1`, `8765` | Dónde escucha |
| `BOOTHS_MASTER_KEY` | se genera | Clave Fernet para cifrar credenciales |
| `BOOTHS_SECURE_COOKIE` | `false` | Ponla en `true` si sirves por HTTPS |
| `GEMINI_API_KEY`, `ANTHROPIC_API_KEY` | — | Alternativa a guardar la clave en Ajustes |
