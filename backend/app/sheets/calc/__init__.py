"""Calculation Engine de REQUIEM Spreadsheet (fase 2).

- `lexer`     convierte la fórmula en piezas sin perder el texto original (así se pueden ajustar referencias).
- `parser`    piezas → árbol de la expresión (precedencia de Excel).
- `rewrite`   ajusta referencias al copiar, rellenar, mover, insertar/eliminar filas o columnas y renombrar hojas.
- `xl`        tipos de valor de Excel (errores, celda vacía) y conversiones entre número, texto y lógico.
- `evaluator` calcula un árbol con un contexto que entrega los valores de las celdas.
- `functions` biblioteca de funciones (nombres en inglés y en español).
- `engine`    dependencias y recálculo dentro de una operación del libro.
"""
