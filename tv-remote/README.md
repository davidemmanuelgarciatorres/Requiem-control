# Control TV

App de Android para controlar la tele con el teléfono. Es independiente del resto del repositorio: vive completa en
esta carpeta, no usa servidor, no tiene cuentas, anuncios ni costos, y nada sale de tu red de casa.

## Qué teles controla

| Tipo de tele | Cómo se conecta | La primera vez |
|---|---|---|
| Roku TV y Roku Express/Stick | Wi‑Fi (ECP, puerto 8060) | Nada |
| Samsung Tizen, 2016 en adelante | Wi‑Fi (WebSocket, 8002/8001) | Aceptar en la tele |
| LG webOS, 2014 en adelante | Wi‑Fi (SSAP, 3001/3000) | Aceptar en la tele |
| Android TV / Google TV: Sony, TCL, Hisense, Xiaomi, Chromecast con Google TV | Wi‑Fi (Remote v2, 6466/6467) | Código de 6 caracteres |
| Cualquiera con control infrarrojo (114 marcas y búsqueda sin saber la marca) | Infrarrojo | Probar códigos |

**Límites reales**

- El infrarrojo necesita que **el teléfono** traiga emisor (muchos Xiaomi, Redmi y Poco). Sin él, una tele que no es smart
  no se puede controlar: no hay forma de hacerlo por software.
- Por Wi‑Fi no están soportadas todavía: Fire TV, Hisense con VIDAA, Vizio, Panasonic y Samsung de 2015 o antes. Con
  infrarrojo sí funcionan si su control es infrarrojo.
- Los botones de apps, texto e «Inicio» dependen del modelo.
- Prender por Wi‑Fi una Samsung o LG apagada depende de que la tele lo tenga activado en sus ajustes.
- Los protocolos de Samsung y Android TV no son públicos (los documentó la comunidad): una actualización de la tele puede
  romperlos.

## Qué se ha probado

Pruebas automáticas con teles simuladas de cada tipo, y el APK instalado en un emulador de Android 10 emparejado con un
Android TV simulado. **Falta probarla con teles reales** y con un emisor infrarrojo real.

## Teles guardadas

La app recuerda las teles agregadas y abre directo en el control de la última que se usó. Cada una se guarda con un
identificador propio (número de serie, UUID o certificado, según la marca): si el módem le cambia la dirección, la app
la busca sola en el Wi‑Fi y actualiza la dirección, sin confundirla con otra tele parecida.

## Compilar

Requisitos: JDK 17 o 21, Gradle 8.14 y el SDK de Android 36 (`ANDROID_HOME`).

```bash
cd tv-remote
gradle :app:assembleRelease        # app/build/outputs/apk/release/app-release.apk
gradle :app:testDebugUnitTest      # pruebas, con teles simuladas
gradle -Dshots=/tmp/capturas :app:testDebugUnitTest --tests '*AppUiTest*'   # además guarda capturas
```

El APK se firma con `app/debug.keystore`, una llave de desarrollo pública: sirve para que una versión nueva se instale
encima de la anterior. **Antes de publicar en Play Store hay que crear una llave privada** y no subirla al repositorio.

## Estructura

```
app/src/main/java/com/requiem/tvremote/
  core/               botones, errores y la interfaz TvClient que cumple cada marca
  net/                Roku, Samsung, LG, Android TV, búsqueda en la red y encendido por red
  ir/                 protocolos infrarrojos, base de códigos y prueba guiada
  data/               teles guardadas
  ui/                 pantallas (Jetpack Compose)
  RemoteController    conexión, fila de órdenes y reconexión
  MainViewModel       estado de la app
tools/                generadores de la base infrarroja y de los datos de prueba
```

Para agregar una marca: una clase nueva en `net/` que cumpla `TvClient`, su `TvKind`, cómo reconocerla en `Discovery` y
cómo crearla en `MainViewModel.createClient`.

## Seguridad

- Solo habla con direcciones de red local; cualquier otra se rechaza en `LocalHttp`.
- Las teles usan certificados autofirmados, imposibles de validar contra una autoridad: la app los acepta. Alguien que ya
  esté dentro de tu Wi‑Fi podría hacerse pasar por tu tele y ver lo que escribes en ella: no mandes contraseñas.
- Las claves que entregan las teles se guardan en el almacenamiento privado de la app y no se respaldan en la nube.

## Créditos

- Códigos infrarrojos: [Flipper-IRDB](https://github.com/logickworkshop/Flipper-IRDB). El proyecto usa CC0‑1.0, aunque
  aclara que sus aportaciones más antiguas no están cubiertas por esa licencia; conviene revisarlo antes de vender la app.
- Íconos: Material Design Icons, de Google (Apache‑2.0).
- Protocolos comprobados contra `androidtvremote2`, `aiowebostv` (Apache‑2.0), `infrared-protocols`, `rokuecp` (MIT) y
  `samsungtvws` (LGPL‑3.0, solo consultada; no se copió código).
- Samsung, LG, Roku, Google TV y las demás marcas son de sus dueños; esta app no está afiliada a ellas.
