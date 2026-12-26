# G. Auditoría de la Fase 4 — Análisis (REQUIEM Spreadsheet)

Fecha: 22 de diciembre de 2026 (publicada el 26) · Rama `claude/requiem-control-spec-f0630a` · Desde el cierre de la
Fase 3 (`be055e9`) hasta el cierre de la Fase 4 (`fc06b1c`).

Este reporte sigue los 10 puntos del documento maestro. Lo que dice «probado» se ejecutó de verdad.

## 1. Funcionalidades implementadas

Todas con servidor (las operaciones pasan por el motor del servidor, se deshacen y quedan en el historial), interfaz,
pruebas y su fila en el registro de `SPREADSHEET.md` (secciones 2.9 a 2.30):

| Área | Qué quedó |
|---|---|
| Buscar y reemplazar (2.9) | Siguiente/anterior, buscar todo en el libro, reemplazar uno o todos, con deshacer |
| Ordenar (2.10) | A→Z, Z→A, cuadro de varios niveles por valores, color de celda o de fuente; con encabezados |
| Filtro (2.11) y filtro avanzado (2.17) | Por valores, condición o color; volver a aplicar; rango de criterios, en su lugar o copiando, registros únicos; en XLSX y ODS |
| Validación de datos (2.12) | Listas, números, fechas, longitud, personalizada; mensajes de entrada y de error; rodear datos no válidos; en XLSX y ODS |
| Formato condicional (2.13) | Reglas, superiores/inferiores, barras, escalas, íconos, fórmula; administrador; en XLSX (con `x14`) y ODS |
| Insertar y eliminar celdas (2.14) | Desplazando, con las fórmulas ajustadas |
| Texto (2.15) | Subíndice, superíndice, orientación, texto vertical, reducir hasta ajustar |
| Tablas (2.16) | 60 estilos de Excel, diseño de tabla, fila de totales, referencias estructuradas, filtro propio; en XLSX y ODS |
| Estilos de celda (2.18) e hipervínculos (2.19) | Galería de 47 estilos; vínculos a páginas, correos, celdas y nombres |
| Esquema y subtotales (2.20) | Agrupar, mostrar/ocultar detalle, subtotales automáticos; en XLSX y ODS |
| Evaluar fórmula e Inspección (2.21) | Paso a paso y celdas vigiladas con su valor en vivo |
| Objetos de dibujo (2.22) | Imágenes, formas, cuadros de texto, íconos, panel de selección, alinear, agrupar; en XLSX |
| Gráficos (2.23) | 14 familias, combinados, líneas de tendencia; diseño y formato; en XLSX |
| Tablas dinámicas, gráficos dinámicos y segmentaciones (2.24) | Motor en el servidor, lista de campos, actualizar; en XLSX |
| Ir a especial y varias áreas (2.25), dividir ventana (2.26), vistas (2.27) | Ctrl+clic, cuatro paneles, vistas con nombre |
| Símbolo, casillas e imagen en celda (2.28), colores alternos (2.29), accesibilidad (2.30) | Con comprobador de todo el libro |
| Fuera de la hoja | Selector de planeta (Tierra, Saturno, Marte) y tema blanco con transición «líquida» |

## 2. Archivos creados

226 archivos: cuadros, paneles y lógica de la hoja en `frontend/src/features/spreadsheet`, motor en
`backend/app/sheets` (y sus lectores y escritores XLSX/ODS en `files/`), pruebas en `backend/tests`, las migraciones
0023 a 0031, `frontend/src/components/planets` y los documentos A–F de `release/`.

## 3. Archivos modificados

114 archivos (+66,788 / −1,336 líneas en total). Los centrales: `backend/app/sheets/ops.py`, `service.py`,
`backend/app/api/workbooks.py`, `frontend/src/features/spreadsheet/WorkbookPage.tsx`, `Grid.tsx`, `commands.ts`,
`menus.ts`, `Chrome.tsx`, los dos diccionarios y la documentación. Dos eliminados (`EarthGlobe.tsx` y `earthMath.ts`),
reemplazados por `components/planets` sin perder funcionalidad.

## 4. Dependencias agregadas

Una: `defusedxml>=0.7.1,<1` en el servidor, para leer XML de archivos subidos sin ataques de entidades. Ninguna en el
cliente. Ningún servicio de pago.

## 5. Arquitectura

- Un solo motor de operaciones en el servidor (`ops.py`): cada operación devuelve su inversa; permisos y plan se
  revisan en el servidor.
- Lo que el libro guarda de más va en columnas JSON con migraciones y la misma seguridad por organización (RLS).
- Los cambios de estructura (insertar, eliminar, mover, renombrar) ajustan todo lo anterior y sus fórmulas.
- Lo que solo lee funciona con permiso de solo lectura y no cambia el libro.
- Cada parte nueva se lee y escribe en XLSX (y en ODS donde el formato lo permite), con pruebas de ida y vuelta.

## 6. Pruebas ejecutadas y 7. Resultados

| Suite | Resultado (22 de diciembre, `fc06b1c`) |
|---|---|
| pytest (servidor) | **1197 pasaron**, 0 fallaron. Repetida el 26 en un entorno nuevo: 1197 pasaron |
| Vitest (cliente) | **454 pruebas pasaron** en 72 archivos |
| ruff, formato, mypy, tsc, ESLint y build | Sin errores |
| Playwright completa (escritorio y Pixel 7, con axe) | **201 pasaron, 0 fallaron**, 1 omitida a propósito (recorrido con teclado, solo escritorio) |

## 8. Errores pendientes

Ninguno conocido en lo que está disponible.

## 9. Limitaciones

Lo que quedó para después se ve como «Próximamente» y está explicado en `SPREADSHEET.md` (secciones 6 y 7):

- Temas del libro: las celdas guardan colores fijos; un tema necesita referencias al tema en cada celda.
- Fondo de hoja, Ecuación, Dibujo (tinta) y Diagrama: cada uno necesita un editor propio.
- Gráficos en ODS y vistas personalizadas en XLSX.
- Las diferencias con Excel están en cada sección (por ejemplo, precedentes y dependientes se muestran como lista).

## 10. Próxima fase

Fase 5 — Datos. Después: 6 IA, 7 BI, 8 Bases de datos, 9 Simulaciones, 10 Automatización y agentes, 11 Colaboración y
seguridad.
