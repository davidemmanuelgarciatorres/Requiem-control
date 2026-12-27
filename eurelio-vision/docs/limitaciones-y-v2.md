# Limitaciones conocidas y mejoras para la V2

## Limitaciones

**No es un dispositivo médico.** No está certificado ni validado. No sirve para diagnosticar, recetar ni decidir sobre
la salud de nadie. No lo uses con pacientes ni con expedientes reales.

- **Nada se ha construido.** Las medidas de la carcasa vienen del modelo y varias dependen de piezas por medir.
- **La óptica está calculada, no medida.** Campo visual de 15.2° × 7.6°, cuatro renglones de diez letras.
- **Brillo.** El combinador solo refleja una parte de la luz del OLED. En interiores debería leerse; al sol, lo más probable es que no.
- **El combinador deja pasar cerca del 30 % de la luz.** Oscurece una zona frente al ojo derecho.
- **Lleva cable.** Es una decisión de seguridad.
- **Peso desigual.** Todo va del lado derecho; puede hacer falta un contrapeso o una cinta.
- **Privacidad por software.** El interruptor bloquea en el programa; no corta la corriente de la cámara ni del
  micrófono. La tapa física sí bloquea la cámara, pero el micrófono no tiene bloqueo físico.
- **El Wi-Fi entre gafas y puente va sin cifrar.** Úsalo en tu red y con datos ficticios.
- **La clave del Wi-Fi y el token quedan guardados sin cifrar en la placa.** Quien tenga la placa puede leerlos. La orden `borrar` los quita.
- **El filtro médico funciona por reglas.** Atrapa las frases comunes, no todas.
- **El reconocimiento de voz se probó con voz sintética,** sin ruido y sin el micrófono real.
- **Las respuestas son ficticias** hasta conectar una plataforma.

## Mejoras para la V2, por prioridad

1. **Interruptor que corte la energía** de cámara y micrófono, con el LED conectado al mismo circuito.
2. **HTTPS entre gafas y puente,** con certificado propio, y cifrado de la memoria de la placa.
3. **Placa de controles fabricada** en lugar de placa perforada. Menos hilos y menos fallas.
4. **Mejor óptica.** Combinador 50/50 de vidrio o prisma, y una micro-OLED más brillante. Es la mejora más cara.
5. **Batería comercial protegida** con cargador integrado, repartida atrás para equilibrar el peso.
6. **Actualización del firmware por Wi-Fi,** firmada, para no volver a necesitar cable.
7. **Armazón a la medida** y opción para quien ya usa lentes graduados.
8. **Bluetooth con el teléfono,** para usarlas fuera de casa.

Un uso clínico real sería otro proyecto: exige evaluación regulatoria (COFEPRIS en México), gestión de riesgos, protección de datos
personales sensibles y asesoría profesional antes de tocar a un paciente.
