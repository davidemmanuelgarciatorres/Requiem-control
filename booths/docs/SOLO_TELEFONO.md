# BOOTHS solo con el teléfono

El servidor puede vivir en tu propio teléfono, dentro de Termux, una app gratuita que da un terminal de Linux sin necesidad de root. No cuesta nada, no pide cuentas ni tarjeta, y tus datos no salen del teléfono salvo lo que envíes a Gemini.

Necesitas un Android de 64 bits (casi todos desde 2017), algo más de 1 GB libre y wifi para la instalación.

## Instalar

1. Descarga **Termux** desde [F-Droid](https://f-droid.org/en/packages/com.termux/) (enlace «Download APK» de la primera versión de la lista) e instálalo. No uses el de Google Play: es una edición distinta, todavía incompleta.
2. Ábrelo, pega esto y pulsa Intro. Tarda unos minutos:

   ```bash
   curl -fsSL https://raw.githubusercontent.com/davidemmanuelgarciatorres/requiem-control/claude/dreamy-clarke-b2wetw/booths/telefono/instalar.sh -o b.sh && bash b.sh
   ```
3. Al final muestra un código. En la app BOOTHS pulsa **El servidor está en este teléfono**, escribe el código y empareja.
4. En la app, **Sistemas → Cerebro**: pega tu clave gratuita de Gemini.

## Para que Android no lo apague

Android cierra lo que trabaja en segundo plano. Haz esto una vez:

- **Batería:** Ajustes del teléfono → Aplicaciones → Termux → Batería → **Sin restricciones**. Lo mismo con BOOTHS.
- **Android 14 o posterior:** Opciones de desarrollador → activa **Inhabilitar restricciones de procesos secundarios**, si aparece.
- No cierres Termux deslizándolo en la lista de apps recientes.

Aun así, algunos fabricantes lo cerrarán de vez en cuando. No se pierde nada: abre Termux y escribe `booths`. Los recordatorios que la app ya había guardado suenan aunque el servidor esté apagado; los trabajos programados y las respuestas no.

## Usarlo sin abrir la app

En la app, **Sistemas → Con la app cerrada**. Todo viene apagado:

1. **Escuchar siempre.** Baja el oído una vez (39 MB) y desde ahí responde a «Booths» con la pantalla apagada: «Booths, pon Cielito lindo en Trebel». Oirás un pitido cuando te escuche. Puedes decirlo de un tirón.
2. **Música sin abrir apps.** Da el permiso que pide Android. No todas las apps de música lo admiten; si la tuya no, BOOTHS te lo dirá.
3. **Usar apps por ti.** Activa el permiso y marca las apps, por ejemplo YouTube. Lo que lea en ellas va a Gemini, así que no marques las que tengan cosas privadas.

## Que te conozca, su voz y las pláticas

En **Sistemas**:

- **Sobre ti.** Escribe o abre un archivo de texto con quién eres y cómo quieres que te trate. Se guarda en tu teléfono, pero acompaña a cada mensaje que va a Gemini: deja fuera lo que no quieras contarle a Google.
- **Lo que aprende.** Al acabar una plática puede proponerte algo que recordar de ti. Está en **Memoria → Por aprobar**: toca «Conservar» o bórralo. Mientras no lo apruebes, no lo usa. Si no lo quieres, dile «ya no me propongas recuerdos».
- **Lo que ya hablaron.** Puedes decirle «¿en qué quedamos con…?» en una conversación nueva. Si borras una conversación, también se le olvida.
- **Mi voz.** Elige una y pulsa «Probar la voz».
- **Pláticas.** Elige cuánto se mete y pulsa «Entrar en la plática», o el botón **Plática** de la pantalla principal. Con «Escuchar siempre» activado también vale decir «Booths, únete a la plática». Avisa en voz alta, escucha a todos y habla cuando aporta algo, también con la pantalla apagada. Para que se vaya, díselo o toca «Salir» en la notificación.

Lo que se diga en una plática pasa por Google. Pregunta antes a los demás y no lo uses en temas privados.

## Si «Usar apps por ti» se apaga solo

Android le quita ese permiso a cualquier app que se cierre a la fuerza, y Xiaomi las cierra así para ahorrar batería. BOOTHS te avisará cuando pase, pero volver a encenderlo solo puedes hacerlo tú. Para que no se repita:

1. Mantén pulsado el icono de BOOTHS → **Información de la aplicación** → **Ahorro de batería** → **Sin restricciones**.
2. En esa misma pantalla, enciende **Inicio automático**.
3. Abre la vista de apps recientes, deja pulsado BOOTHS y toca el **candado**. No uses «Limpiar» ni la cierres deslizando.
4. No uses «Forzar detención» con BOOTHS. Para apagarlo, `booths parar`.
5. Quita la burbuja de accesibilidad: Ajustes → Accesibilidad → Apps descargadas → BOOTHS → apaga solo **Acceso directo**. No hace falta, y tocarla puede apagar el permiso.

Si aun así dura poco, mira en Ajustes → Seguridad y privacidad si tienes encendida la **Protección avanzada**. Desde Android 17 apaga este permiso en las apps que no son de accesibilidad. Protege de verdad contra apps maliciosas: decide tú qué te importa más.

## Si Play Protect no deja instalar la app

BOOTHS pide accesibilidad y acceso a notificaciones, y no viene de Play Store: es justo lo que Play Protect bloquea. Si confías en este APK, en Play Store → tu foto → **Play Protect** → engrane, apaga el análisis, instala y **vuelve a encenderlo enseguida**: es lo que te protege de las demás.

## Si oyes la voz del teléfono en vez de la mía

La voz propia es gratis con cuota. BOOTHS prueba cuatro modelos con la misma voz antes de rendirse. En **Sistemas → Comprobar todo**, «Voz propia» dice cuál usa o por qué no puede.

## Si un permiso sale en gris

Ajustes → Aplicaciones → BOOTHS → tres puntos → **Permitir ajustes restringidos**. En Xiaomi, permite también «Abrir ventanas nuevas en segundo plano» y «Mostrar en pantalla de bloqueo».

Tras reiniciar el teléfono, enciende el servidor y abre BOOTHS una vez.

## Cada día

Abre Termux y escribe:

| Orden | Qué hace |
|---|---|
| `booths` | Enciende el servidor y abre la app para que despierte. Hazlo tras reiniciar el teléfono |
| `booths parar` | Apaga el servidor y duerme la app |
| `booths estado` | Dice si está encendido |
| `booths codigo` | Código para otro dispositivo |
| `booths copia` | Copia de seguridad en `~/.booths/backups` |
| `booths registro` | Últimos mensajes, por si algo falla |
| `booths actualizar` | Instala la última versión sin tocar tus datos |

Para que arranque solo al encender el teléfono, instala también [Termux:Boot](https://f-droid.org/en/packages/com.termux.boot/) y ábrelo una vez. Si lo apagaste con `booths parar`, seguirá apagado después de reiniciar.

### Apagado de verdad

Con `booths parar` la app también duerme: micrófono cerrado, sin avisos, sin recordatorios y sin consultas. Abrirla no enciende nada; solo despierta cuando escribes `booths`. Los recordatorios que vencieron mientras dormía salen al despertar.

El permiso «Usar apps por ti» sigue dado, para que no tengas que activarlo cada vez, pero BOOTHS deja de recibir lo que pasa en pantalla. Si prefieres que tampoco quede el permiso, usa después «Forzar detención» y vuelve a activarlo a mano cuando lo necesites.

Necesita la app 0.3.2. Si Android pregunta si Termux puede abrir BOOTHS, permítelo. Para cerrar también Termux, escribe `exit`.

## Lo que debes saber

- **Si pierdes el teléfono o desinstalas Termux, pierdes los datos.** Las copias están en el mismo teléfono: guarda una fuera de vez en cuando. `termux-setup-storage` da acceso a Descargas; después, `cp ~/.booths/backups/*.db ~/storage/downloads/`.
- El servidor solo escucha dentro del teléfono: nadie de tu red puede entrar.
- Gasta algo de batería. Si te importa, enciéndelo solo cuando lo uses.
- La lectura de texto en fotos la hace la app. Los PDF escaneados no se pueden leer en esta instalación.

## Por qué no una nube gratuita

Consultado el 24-12-2026: no encontré ninguna que fuera a la vez gratuita, sin tarjeta, siempre encendida y que conservara los datos.

| Servicio | Problema |
|---|---|
| Render | Se duerme a los 15 minutos y [borra los datos](https://render.com/docs/free) al hacerlo |
| Hugging Face Spaces | Los servidores Docker [exigen la suscripción](https://huggingface.co/docs/huggingface_hub/en/guides/manage-spaces) |
| Fly.io | Gratis solo una semana sin tarjeta, según comparativas |
| Blitz.cloud | Se duerme a los 30 minutos; es poco conocido para confiarle tu memoria personal |

Además, en cualquiera de ellos tu memoria y tus documentos estarían en el equipo de otra empresa.
