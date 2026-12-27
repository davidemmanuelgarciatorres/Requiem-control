# Resultados de las pruebas

Fecha: 26 y 27 de diciembre de 2026. **Ninguna prueba se hizo con hardware físico**, porque no hay piezas compradas.
Los pasos para hacerlas cuando lleguen están en [pruebas.md](pruebas.md).

## Lo que se probó de verdad

| Qué | Cómo | Resultado |
|---|---|---|
| Lógica de pantallas y permisos | Compilada con detectores de errores de memoria y 2 millones de eventos al azar | 49 comprobaciones, 0 fallas, ninguna captura sin permiso |
| Firmware para la XIAO | Compilación completa con PlatformIO | Compila sin advertencias. Flash 37.8 %, RAM 18.6 % |
| Firmware en ejecución | El binario arrancado en el emulador QEMU de Espressif, con cámara, micrófono y red sustituidos | Arranca en privado, pide permiso, responde, cancela con privacidad y repite 8 ciclos sin perder memoria |
| Puente | 15 pruebas: token, permiso, límites de tamaño, contenido falso, rutas, registro y filtro | Pasan las 14 que no piden Vosk |
| Voz a texto | Voz sintética en español con Vosk, sin internet | Reconoció los 4 comandos y las 2 frases del guion |
| Recorrido completo | Núcleo del firmware hablando por HTTP con el puente real | Pregunta, foto por voz con segundo permiso y puente caído |
| Diseño electrónico | Reglas automáticas sobre `data/wiring.json` | 10 de 10 |
| Óptica | Trazado de rayos | 0.75 píxeles de borrosidad en la orilla |
| Modelo 3D | Cada STL revisado como sólido cerrado | 31 piezas, 13 imprimibles |
| Simulador | Navegador Chromium, en computadora y en tamaño de teléfono (360 px), sin internet | 13 pruebas en cada tamaño |
| Panel de las gafas | La página real contra un servidor de prueba | PIN, configuración y prueba de micrófono |

## Fallas encontradas y corregidas

- La pantalla de permiso podía cancelarse sola: el reloj del ciclo iba unos milisegundos atrás del evento y la resta se
  desbordaba. Corregido y con prueba propia.
- La lente elegida al principio daba más de 8 píxeles de borrosidad. Se cambió antes de comprar nada.
- El reconocimiento de voz se comía palabras («tomar foto» → «toma o»; «qué medicamento debo tomar» → «medicamento
  tomar»). Ahora los comandos se vuelven a oír con vocabulario reducido y el filtro médico reconoce la frase incompleta.
- El puente cerraba la conexión antes de leer los datos y el cliente no alcanzaba a ver «Token incorrecto».
- En un equipo sin tarjeta gráfica el simulador se ponía lento. Ahora baja la calidad por sí solo cuando los cuadros tardan
  demasiado.

## Lo que sigue sin saberse

- Si el OLED tiene brillo suficiente a través del combinador.
- Si las medidas de la carcasa coinciden con las piezas reales y si las impresiones ensamblan.
- Temperatura y consumo reales.
- Alcance del Wi-Fi con la antena junto a la cabeza.
- Calidad del micrófono dentro de la caja y del reconocimiento con voz humana y ruido.
- Si son cómodas.
