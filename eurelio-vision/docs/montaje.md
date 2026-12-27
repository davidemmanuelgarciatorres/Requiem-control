# Montaje

Primero todo en la mesa. Las gafas se arman solo cuando las pruebas E1 a E6 de [pruebas.md](pruebas.md) pasaron. La
misma secuencia está animada en la sección **Armado** del simulador.

## Herramientas

Cautín de punta fina, estaño, multímetro, pinzas, sierra fina, lija de 400, regla o calibrador y destornillador M2.
No están incluidas en el costo.

## Reglas de seguridad

- **Nada de baterías de litio sueltas.** La XIAO tiene almohadillas para batería en la parte de atrás: no se usan. La
  energía llega por USB-C desde un cargador de 5 V o una batería externa comercial con protección.
- Desconecta el USB antes de soldar o cambiar un cable.
- Lija y redondea los bordes del acrílico: queda a 3 cm del ojo.
- No las uses al caminar, manejar ni operar máquinas. El combinador oscurece parte de tu vista.
- Si algo huele raro o quema al tocarlo, desconecta el USB.

## Antes de imprimir: mide

El modelo usa medidas publicadas y otras **provisionales**. Con las piezas en la mano, compara con las fichas del
simulador:

| Mide | Por qué |
|---|---|
| Placa OLED: ancho, alto y posición de los pines | Entra justa en el carro de enfoque |
| XIAO con la placa Sense: grosor total | Define la profundidad de la caja |
| Cámara: tamaño y altura del lente | La ventana es de 7.2 mm |
| Conector del cable USB-C | Debe entrar por debajo de la caja |
| Lente: diámetro y distancia focal (prueba O1) | Decide si enfoca |

Si algo cambia, ajusta los números al inicio de `cad/model.py` o `cad/optics.py` y corre `python cad/build.py`: rehace
STL, STEP y GLB.

## Impresión 3D

Son 13 archivos en `exports/stl/`, unos 40 g en PLA macizo. Boquilla de 0.4 mm, capa de 0.16 mm, 4 paredes, soportes solo desde
la cama. Imprime en negro mate la carcasa óptica y su tapa: un interior claro llena la imagen de reflejos. PLA+ sirve
para la prueba; PETG aguanta mejor el calor de la placa. `clip_usb.stl` trae dos piezas, y así debe ser.

## Etapa 1: mesa de pruebas

Conecta con el USB desconectado, siguiendo `exports/diagramas/eurelio-vision-v1.pdf`:

| De la XIAO | A | Color sugerido |
|---|---|---|
| 3V3 | VCC del OLED | Rojo |
| GND | GND del OLED | Negro |
| D4 (GPIO5) | SDA del OLED | Azul |
| D5 (GPIO6) | SCL del OLED | Amarillo |
| GND | Botones, interruptor y cátodo del LED | Negro |
| D0 (GPIO1) | Botón A | Verde |
| D1 (GPIO2) | Botón B | Blanco |
| D7 (GPIO44) | Interruptor de privacidad | Naranja |
| D3 (GPIO4) | Resistencia de 330 Ω y luego ánodo del LED | — |

> El orden de los pines del OLED cambia entre fabricantes. Lee lo que dice **tu** placa, no copies la posición de una foto.

Encaja la placa Sense sobre la XIAO y conecta la antena **antes** de encender el Wi-Fi. Corre las pruebas E1 a E6.

## Etapa 2: óptica en la mesa

1. Mide la focal de la lente (O1). Debe quedar cerca de 45 mm.
2. Corta el combinador de 22 × 20 mm y el espejo de 25 × 17 mm de la misma lámina, con la película puesta. Lija los bordes.
3. Imprime solo la carcasa óptica, el aro, el carro y la tapa.
4. Monta y enfoca moviendo el carro. Haz las pruebas O2 a O5.

## Etapa 3: armado en nueve pasos

1. **Estructura vacía.** Atornilla las patillas al armazón con dos tornillos M2. Deben abrir y cerrar sin juego.
2. **Controlador.** Suelda los hilos. Coloca la caja en la esquina derecha y mete la XIAO con el USB-C hacia abajo.
3. **Cámara y micrófono.** Encaja la placa Sense. Conecta la antena y pégala en la patilla, lejos del cable USB.
4. **Pantalla.** Pega el OLED al carro con el lado largo de la imagen en vertical y deslízalo dentro del visor.
5. **Sistema óptico.** Pega el espejo en su plano inclinado, asienta la lente con su aro y desliza el combinador en las
   ranuras a 45°, con la cara reflejante hacia la lente.
6. **Controles y cableado.** Corta la placa perforada a 41 × 7.4 mm, suelda botones e interruptor y móntala en la base.
   Deja holgura en la bisagra: abre y cierra diez veces y revisa que ningún hilo jale.
7. **Alimentación.** Fija el cable USB con los dos clips antes de conectarlo, para que un tirón no llegue a la placa.
8. **Cierre.** Pon las tapas, desliza la tapa de la cámara en sus rieles y aprieta los tornillos sin forzar el plástico.
9. **Resultado final.** Repite E1 a E6 y S1 a S5 antes de ponértelas.

El visor se mueve ±4 mm a los lados sobre las ranuras de la ceja para ajustarlo a tu distancia entre pupilas.
Si la imagen sale al revés, no desarmes: usa «Voltear» en el panel de configuración.
