"""Import & Export Engine de REQUIEM Spreadsheet.

Importar: archivo → validación por contenido (nunca por el nombre) → lectura a `BookData` (celdas con su entrada,
valor y formato; hojas con tamaños, combinadas, ocultas e inmovilizado) → libro nuevo → recálculo con el motor de
REQUIEM → informe con lo que no se pudo conservar y con las fórmulas cuyo resultado difiere del que guardó la
aplicación que creó el archivo.

Exportar: el libro guardado en el servidor → XLSX (todas las hojas, fórmulas traducidas al formato de Excel y con su
resultado guardado) o CSV/TSV (una hoja, con los valores como se ven y protegido contra inyección de fórmulas).
"""
