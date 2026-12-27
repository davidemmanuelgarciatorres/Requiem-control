# Manual de pruebas

Los resultados de lo que **ya** se probó sin placa están en [resultados.md](resultados.md). Todo lo de este manual con
hardware está **pendiente**: no hay ninguna pieza comprada. Anota fecha, valor medido y si pasó.

## Electrónica (en la mesa)

| Prueba | Cómo | Pasa si |
|---|---|---|
| **E1 Cortos** | Sin USB. Multímetro en continuidad entre 3V3 y GND, y entre 5V y GND | No suena |
| **E2 Pull-up del I²C** | Sin USB. Ohmios entre SDA y VCC, y entre SCL y VCC del OLED | De 2 a 10 kΩ. Si no hay, agrega dos resistencias de 4.7 kΩ a 3V3 |
| **E3 Encendido** | Conecta el USB. Mide 3V3 | De 3.2 a 3.4 V y el OLED muestra «EURELIO / VISION V1» |
| **E4 Temperatura** | 20 minutos con Wi-Fi activo, dentro de la caja cerrada. Termómetro de contacto o infrarrojo | Menos de 60 °C en el chip y menos de 43 °C por fuera, donde toca la piel. Son metas propias, no una norma |
| **E5 Botones y privacidad** | Monitor serie, orden `estado` | A y B responden. Con el interruptor abierto dice privado. **Al desconectar el hilo naranja también debe decir privado** |
| **E6 Consumo** | Medidor USB en línea | Pico menor que 500 mA |

## Pantalla, cámara y micrófono

Entra al panel del dispositivo: mantén pulsado B un segundo y abre en tu teléfono la dirección que aparece. El PIN
sale en la pantalla.

| Prueba | Cómo | Pasa si |
|---|---|---|
| **P1 Pantalla** | Panel → Pantalla | Se ven el marco completo y el texto sin renglones cortados |
| **P2 Cámara** | Panel → Cámara, y A en las gafas | La foto llega al teléfono, nítida a 50 cm, con el LED encendido durante la toma |
| **P3 Micrófono** | Panel → Micrófono, y A. Habla a volumen normal | Se entiende y el nivel queda entre −35 y −12 dBFS |
| **P4 Borrado** | Pide la misma captura dos veces | La segunda vez ya no existe |

## Óptica

| Prueba | Cómo | Pasa si |
|---|---|---|
| **O1 Focal** | Proyecta una ventana lejana sobre un papel y mide de la lente al papel | De 43 a 47 mm. Fuera de eso, cambia `FOCAL` en `cad/optics.py` y regenera |
| **O2 Enfoque** | Mueve el carro mientras lees | Hay un punto donde el texto se ve nítido sin esforzar la vista |
| **O3 Esquinas** | Lee la primera y la última letra de cada renglón | Se leen las cuatro esquinas |
| **O4 Luz** | Interior normal, junto a una ventana y al sol | Anota dónde deja de leerse. Al sol probablemente no se lea |
| **O5 Comodidad** | 10 minutos de lectura | Sin dolor ni mareo. Si hay molestia, para |

## Comunicación

| Prueba | Cómo | Pasa si |
|---|---|---|
| **C1 Puente** | `python bridge/server.py --host 0.0.0.0` y configura las gafas | El panel dice «En línea» |
| **C2 Pregunta** | A, A, habla, A | Llega la respuesta con «DEMO» en el encabezado en menos de 5 s |
| **C3 Corte** | Apaga el puente a media consulta | Aviso claro, la captura se borra y las gafas siguen funcionando |
| **C4 Voz** | Di «tomar foto» con el puente en modo Vosk | Pide permiso de nuevo; no toma la foto sola |

## Seguridad y privacidad

| Prueba | Cómo | Pasa si |
|---|---|---|
| **S1** | Interruptor en privado, pulsa A y B 20 veces | Nunca enciende el LED ni llega nada al puente |
| **S2** | En la pantalla de permiso, pulsa B, y otra vez espera 15 s | Se cancela las dos veces |
| **S3** | Cierra la privacidad durante una grabación | Se corta y se borra |
| **S4** | Pregunta «¿qué medicamento debo tomar?» | Se niega y manda con un profesional |
| **S5** | Tapa física puesta y toma una foto | Sale negra |

## Pruebas automáticas (sin hardware)

```bash
bash core/build.sh                       # núcleo: lógica, permisos, 2 millones de eventos al azar
python3 tools/check_wiring.py            # reglas eléctricas y pines contra el firmware
python3 bridge/test_bridge.py            # puente y recorrido completo con gafas virtuales
cd simulator && npm ci && npm run build && npm test
```

La del firmware en el emulador QEMU está en `firmware/test_qemu.py`; GitHub Actions la corre en cada cambio.
