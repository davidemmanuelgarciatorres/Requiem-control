"""REQUIEM Spreadsheet — motor de hojas de cálculo de REQUIEM Control.

Módulos (cada uno con una responsabilidad; se comunican por las estructuras de `refs` y `ops`):

- `refs`     direcciones A1, columnas y rectángulos (límites de Excel: 1,048,576 × 16,384).
- `values`   interpreta lo que la persona escribe (número, porcentaje, moneda, fecha, hora, lógico, error, texto).
- `styles`   formato de celda validado (fuente, colores, alineación, bordes, formato numérico).
- `ops`      Spreadsheet Engine: cada cambio es una operación validada que produce su inversa.
- `service`  libros (crear, duplicar, papelera), aplicar operaciones por revisión, deshacer, historial, lectura
             por ventana visible (nunca se envía la hoja completa al navegador).

Motores de fases posteriores (Calculation, Import/Export, Data, Visualization, AI, BI, Database, Simulation,
Automation, Collaboration) se conectan aquí sin cambiar este núcleo: ver docs/SPREADSHEET.md.
"""
