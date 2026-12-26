"""IA en la hoja (Fase 6). El motor calcula y propone; el modelo de lenguaje, si hay uno configurado, solo entiende
peticiones que las reglas no entienden y redacta. Nada cambia en el libro hasta que una persona acepta la propuesta:

- `table.py`: la tabla de datos que rodea a la celda activa (columnas, tipos y valores).
- `ask.py`: preguntas y fórmulas en lenguaje natural, con reglas (sin modelo).
- `insights.py`: hallazgos de una tabla (tendencias, concentración, atípicos, correlaciones, calidad).
- `cleaning.py`: propuestas de limpieza; `report.py`: el informe con fórmulas vivas; `explain.py`: explicaciones.
- `guard.py`: ninguna cifra que no esté en los datos llega a la persona.
- `runs.py`: guarda cada petición, la aplica cuando se autoriza y la deshace.
"""
