# REQUIEM Spreadsheet — documentación técnica

Última actualización: 2026-12-26 · Estado: **Fases 1 (Núcleo), 2 (Cálculo), 3 (Compatibilidad), 4 (Análisis), 5 (Datos) y 6 (IA en la hoja) terminadas · Sigue la Fase 7 (Inteligencia de negocios)**

Especificación principal: «Documento maestro — REQUIEM Spreadsheet, Data Intelligence & Business Automation».
El documento llegó en dos partes; con las secciones 14 a 28 (recibidas el 2026-12-01) está **completo**. La
sección 8 de este archivo relaciona cada sección nueva con el plan.

## 1. Diagnóstico (Fase 0)

REQUIEM Spreadsheet se construye **dentro** de REQUIEM Control, sin reconstruir nada:

| Se reutiliza | Para qué |
|---|---|
| FastAPI + SQLAlchemy 2 + Alembic + PostgreSQL 16 con RLS (`app_current_org()`) | Libros, hojas y celdas aislados por organización en la propia base de datos |
| Sesiones, CSRF, rangos y permisos (`data.read` lee, `data.write` edita) | Mismos permisos que el módulo de Datos; se verifican en el servidor |
| Registro de auditoría (`app/audit.py`) | Crear, renombrar, duplicar, papelera, restaurar y borrar libros |
| React 19 + TypeScript estricto + Vite, i18n es/en, sistema de diseño `rc-*`, lucide-react | Interfaz con la identidad visual de REQUIEM |
| Vitest, Playwright (escritorio + Pixel 7) y axe | Pruebas unitarias, de punta a punta y de accesibilidad |
| `app/ingestion` (pandas + openpyxl), `app/exports.py` | Fase 3: importar y exportar XLSX/CSV |
| `app/reality` (escenarios, sensibilidad, Monte Carlo) | Fase 9: simulaciones |
| `app/ai_gateway.py`, `app/assistant.py` (costos, límites, caché, aprobación) | Fase 6: IA con acciones autorizadas |
| `app/automations.py`, `app/agents`, `app/worker.py` | Fase 10: automatización |
| `app/integrations` (Google Sheets/Drive) | Motor de integraciones |

**Dependencias nuevas:** ninguna en las Fases 1 y 2 (el motor de cálculo usa solo la biblioteca estándar de Python; la
interfaz, solo lo que ya tenía REQUIEM). En la Fase 3, **xlrd 2.0.2** (licencia BSD, Python puro, gratuita) para leer
libros `.xls` de Excel 97-2003, y sus tipos `types-xlrd` solo para el análisis estático. Todo lo demás (ODS, XML de
Excel 2003, HTML, JSON, SQL) usa la biblioteca estándar.

## 2. Arquitectura: los 14 motores

Cada motor tiene una responsabilidad y se comunica por interfaces internas (operaciones validadas, rangos
`Rect`, valores tipados), no por detalles de implementación.

| # | Motor | Estado | Dónde vive |
|---|---|---|---|
| 1 | Spreadsheet Engine | ✅ Fase 1 | `backend/app/sheets/` (`ops.py`, `service.py`, `refs.py`, `values.py`, `styles.py`), `frontend/src/features/spreadsheet/` |
| 2 | Calculation Engine | ✅ Fase 2 | `backend/app/sheets/calc/` (lexer, parser, reescritura de referencias, referencias a tablas, evaluador, 191 funciones, recálculo incremental), `frontend/src/features/spreadsheet/` (`FormulaAssist.tsx`, `FormulaDialogs.tsx`, `model/formula.ts`) |
| 3 | Data Engine | ✅ Fase 5 (faltan conexiones guardadas y el editor de pasos de «Transformar datos») | `backend/app/sheets/` (`textcols.py`, `cleanup.py`, `column_stats.py`, `consolidate.py`), `frontend/src/features/spreadsheet/` (`useDataTools.tsx`, `DataToolDialogs.tsx`, `TextToColumnsDialog.tsx`, `ConsolidateDialog.tsx`, `model/flashfill.ts`, `model/textcols.ts`) |
| 4 | Visualization Engine | 🔧 Fase 4 (gráficos ✅ en la hoja y en XLSX; tablas dinámicas y gráficos dinámicos ✅ en la hoja y en XLSX; segmentaciones ✅ en la hoja y en XLSX; faltan gráficos y tablas dinámicas en ODS) | `backend/app/sheets/charts.py`, `chart_data.py`, `pivots.py`, `pivot_engine.py`, `pivot_source.py`, `files/xlsx_pivots.py`, `pivot_charts.py`, `slicers.py`, `files/xlsx_slicers.py`; `frontend/src/features/spreadsheet/` (`ChartView.tsx`, `chartPlots.tsx`, `ChartDialog.tsx`, `ChartFormat.tsx`, `model/charts.ts`, `PivotDialogs.tsx`, `PivotPane.tsx`, `usePivots.tsx`, `model/pivots.ts`, `SlicerView.tsx`, `SlicerDialogs.tsx`, `useSlicers.tsx`, `model/slicers.ts`) |
| 5 | AI Engine | ✅ Fase 6 (contesta con reglas; con una clave de proveedor en el servidor, también con un modelo) | `backend/app/sheets/ai/` (`runs.py`, `table.py`, `ask.py`, `insights.py`, `cleaning.py`, `report.py`, `explain.py`, `guard.py`), `backend/app/sheets/spelling.py`, `frontend/src/features/spreadsheet/` (`useAI.tsx`, `AIPanel.tsx`, `model/ai.ts`, `SpellingDialog.tsx`, `model/spelling.ts`); usa `app/ai_gateway.py` |
| 6 | Automation Engine | ⏳ Fase 10 | Reutilizará `app/automations.py` y `app/worker.py` |
| 7 | Database Engine | ⏳ Fase 8 | — |
| 8 | Business Intelligence Engine | ⏳ Fase 7 | Reutilizará reportes y tablero |
| 9 | Simulation Engine | ⏳ Fase 9 | Reutilizará `app/reality` |
| 10 | Collaboration Engine | 🟡 Base | Revisión por libro y política de conflictos (abajo); comentarios, compartir y tiempo real en la Fase 11 |
| 11 | Security & Permissions Engine | ✅ Base | RLS por organización en las 4 tablas, permisos en el servidor, límites |
| 12 | Audit Engine | ✅ Base | Auditoría de libros + historial de cambios por revisión (`workbook_ops`) |
| 13 | Integration Engine | ⏳ | Reutilizará `app/integrations` |
| 14 | Import & Export Engine | ✅ Fase 3 | `backend/app/sheets/files/` (XLSX/XLSM, XLS, ODS, XML de Excel 2003, HTML, CSV, TSV, TXT, JSON y SQL; a un libro nuevo o al libro abierto), `backend/app/sheets/page.py` (configuración de página), `frontend/src/features/spreadsheet/` (`FileDialogs.tsx`, `PrintDialogs.tsx`, `model/print.ts`: vista previa, impresión y PDF desde el navegador). Nombres definidos en el motor de cálculo (`NameDialogs.tsx`). Pendiente: configuración de página en ODS y PDF generado en el servidor |

### 2.1 Modelo de datos (migración `0019_spreadsheet_core`)

| Tabla | Contenido |
|---|---|
| `workbooks` | nombre, configuración regional (`locale`, `decimal`, `dmy`, `timezone`, `calc`), revisión, papelera (`deleted_at`) |
| `workbook_sheets` | posición, nombre (único sin mayúsculas por libro), color, oculta, filas/columnas, inmovilizar, anchos/altos, ocultas, combinadas |
| `sheet_cells` | **dispersa**: solo celdas con contenido o formato; `input` (lo escrito), `value` (valor tipado) y `style` |
| `workbook_ops` | historial: lote, su inversa, usuario y revisión (única por libro) |

Las cuatro tablas tienen RLS (`organization_id = app_current_org()`) y permisos solo para `requiem_app`.

Migración `0020_spreadsheet_formulas` (Fase 2):

| Tabla / columna | Contenido |
|---|---|
| `workbooks.calc_version` | versión del motor con la que se calcularon los valores; si el motor cambia, el libro se recalcula completo al abrirse |
| `sheet_formulas` | una fila por celda con fórmula (hoja, fila, columna) y si es volátil (índice parcial para encontrar las volátiles) |
| `sheet_formula_refs` | cada rango que lee cada fórmula (hoja leída y rectángulo `r0,c0,r1,c1`), con índice por hoja y columna: es el grafo de dependencias |

También con RLS por organización y permisos solo para `requiem_app` (incluida la secuencia de `sheet_formula_refs`).

### 2.2 Operaciones (Spreadsheet Engine)

Todo cambio es un **lote de operaciones** validado (`POST /api/workbooks/{id}/ops`) que se aplica en una transacción
y devuelve su **inversa**. Deshacer = aplicar la inversa; rehacer = aplicar la inversa de esa inversa.

`set_cells` · `restore_cells` · `clear` (todo / contenido / formato) · `style` · `insert_rows` / `delete_rows` /
`insert_cols` / `delete_cols` (mueven celdas, tamaños, ocultas, combinadas e inmovilizado) · **`insert_cells`** /
**`delete_cells`** (Insertar y Eliminar celdas desplazando, Fase 4; ver 2.14) · `resize` · `hide` / `unhide` ·
`merge` / `unmerge` · `freeze` · `grid_size` · `sheet_add` / `sheet_delete` / `sheet_restore` / `sheet_rename` /
`sheet_update` (color, ocultar) / `sheet_move` / `sheet_duplicate` · **`copy`** (pegar, pegado especial —valores,
formato, transpuesto—, mover con cortar, pincel de formato y rellenar; repite el patrón en múltiplos exactos como
Excel y lleva las celdas combinadas) · **`replace`** (Buscar y reemplazar, Fase 4; ver 2.9) · **`sort`** (Ordenar,
Fase 4; ver 2.10) y su inversa **`permute`** (devuelve cada fila o columna a su lugar) · **`filter`** /
**`filter_column`** / **`filter_apply`** (Filtrar, Fase 4; ver 2.11) y su inversa **`filter_restore`** ·
**`table_add`** / **`table_update`** / **`table_delete`** (Tablas con formato, Fase 4; ver 2.16) y su inversa
**`table_restore`**. `clear` y `style` aceptan `visible: true`: como Excel, con el filtro ocultando filas solo
cambian las que se ven.

Al escribir, el servidor interpreta el texto como Excel: números con separadores, moneda (`$1,200.50`), porcentajes,
negativos entre paréntesis, notación científica, fechas día/mes o ISO (número de serie de Excel), horas, VERDADERO/FALSO
(español o inglés), errores (`#N/A`…) y el apóstrofo para forzar texto. Pone el formato numérico automático.

**Fórmulas en las operaciones (Fase 2):** copiar, pegar, transponer y rellenar desplazan las referencias relativas
(las absolutas `$A$1` no); cortar y pegar mueve la fórmula sin cambiarla y **las fórmulas que leían las celdas movidas
las siguen**; insertar o eliminar filas/columnas ajusta las fórmulas de todas las hojas (una referencia a una fila
eliminada se vuelve `#REF!`); renombrar una hoja reescribe las fórmulas que la leen y eliminarla deja `#REF!`. Todo
esto entra en la inversa del lote, así que deshacer devuelve exactamente las fórmulas anteriores. La operación
`recalc` (`scope`: `all` o `volatile`) recalcula a petición (F9) o al abrir el libro.

**Conflictos:** cada lote lleva la revisión que conoce el navegador. Si otra persona cambió el libro, los cambios de
celdas se combinan (gana el último) y la respuesta pide volver a leer; los cambios de estructura con revisión
vieja se rechazan (`409 workbook.conflict`) y la interfaz recarga y avisa.

**Límites (servidor):** 50,000 celdas por lote · 50,000 celdas por cambio de formato · 100,000 celdas con contenido
por borrado (para poder deshacer) · 200,000 celdas con contenido por hoja (más grande: módulo de Datos) · 200 hojas
por libro · 200 operaciones por lote · 500 libros por organización · 32,767 caracteres por celda · cuadrícula máxima
de Excel (1,048,576 × 16,384) · ordenar: hasta 200,000 celdas con contenido, 64 niveles y listas de 1,000 elementos ·
filtrar: hasta 200,000 filas de datos, 10,000 valores distintos en la lista de una columna (como Excel) y 255
caracteres por condición.

### 2.3 API

| Método y ruta | Permiso |
|---|---|
| `GET /api/workbooks` (`?trash=true`) | `data.read` |
| `POST /api/workbooks` · `PATCH /api/workbooks/{id}` · `POST …/duplicate` · `DELETE …` (`?permanent=true` solo desde la papelera) · `POST …/restore` | `data.write` |
| `GET /api/workbooks/{id}` · `GET …/sheets/{sid}/cells?r0&c0&r1&c1` · `GET …/history` | `data.read` |
| `POST /api/workbooks/{id}/ops` | `data.write` |
| `GET /api/workbooks/functions` (catálogo bilingüe: nombre, categoría, sintaxis, descripción) | `data.read` |
| `GET /api/workbooks/{id}/sheets/{sid}/trace?r&c` (precedentes y dependientes de una celda) · `GET …/sheets/{sid}/errors` (celdas con error, máximo 500) | `data.read` |
| `GET /api/workbooks/{id}/sheets/{sid}/region?r0&c0&r1&c1&expand=true\|false` (Ordenar: el bloque de datos de la celda o la selección —o solo la selección—, si tiene encabezados, sus títulos, el tipo de cada columna y sus colores) | `data.read` |
| `GET /api/workbooks/{id}/sheets/{sid}/filter/values?col` (Filtrar: la lista de la columna —valores distintos con cuántas veces aparecen, vacías, tipo que más hay y colores de relleno y de fuente—, solo de las filas que pasan los criterios de las otras columnas) | `data.read` |
| `POST /api/workbooks/{id}/find` (Buscar: texto, hoja activa, hoja / selección / libro, fórmulas o valores, mayúsculas, toda la celda, por filas o columnas). Es una lectura; va por POST para que lo buscado no quede en la dirección ni en los registros | `data.read` |
| `POST /api/workbooks/import` (multipart, campo `file`): crea un libro con un XLSX/XLSM/ODS/CSV/TSV y devuelve `{workbook, report}`. Cuenta como importación del plan | `data.write` + límite mensual `imports` |
| `GET /api/workbooks/{id}/export?format=xlsx\|ods\|csv\|tsv[&sheet={sid}]`: descarga con `Content-Disposition` (nombre con acentos en `filename*`) | `data.read` |

### 2.4 Interfaz (`frontend/src/features/spreadsheet/`)

| Archivo | Responsabilidad |
|---|---|
| `WorkbooksPage.tsx` | Lista de libros, papelera, crear, renombrar, duplicar, restaurar, borrar para siempre |
| `WorkbookPage.tsx` | Une estado, cuadrícula, barras, comandos, diálogos y portapapeles |
| `useWorkbook.ts` | Caché de celdas por bloques de 100×26 (nunca baja la hoja completa), cola de cambios con revisión, deshacer/rehacer, reintento sin conexión, recarga ante conflicto, pausa de la edición mientras viaja una inserción/eliminación |
| `Grid.tsx` + `layout.ts` | Cuadrícula virtualizada (solo lo visible), combinadas, desbordamiento de texto, inmovilizar con `sticky`, redimensionar y autoajustar, teclado como Excel (Enter deja la hoja lista para la celda siguiente; el texto que llega sin tecla —dictado, teclado en pantalla— empieza a editar la celda), toque y doble toque, ARIA `grid/row/gridcell`; texto con color automático legible sobre rellenos (`model/color.ts`) |
| `CellText.tsx` + `measure.ts` + `OrientationDialog.tsx` | El texto de cada celda (en la cuadrícula y al imprimir) con subíndice o superíndice, girado, vertical o reducido hasta caber; medir el texto con la fuente de la hoja (también para autoajustar); el diálogo «Orientación del texto» |
| `Chrome.tsx` | Menús (15, más «Diseño de tabla» cuando la celda activa está en una tabla y «Formato de forma» con objetos seleccionados y «Diseño de gráfico» con un gráfico seleccionado), barra de herramientas, barra de fórmulas y cuadro de nombre, pestañas, barra de estado |
| `Dialogs.tsx` | Información, historial, configuración, atajos, formato de número, confirmación, menú contextual |
| `commands.ts` + `menus.ts` | Inventario de menús con la fase de cada opción y el comando de cada opción disponible |
| `useClipboard.ts` + `model/clipboard.ts` + `model/paste.ts` | Copiar/cortar/pegar con REQUIEM, Excel y Google Sheets (TSV y tabla HTML) |
| `model/numfmt.ts`, `model/a1.ts`, `model/style.ts` | Formatos numéricos de Excel, direcciones A1, combinar formatos |
| `FormulaAssist.tsx` + `model/formula.ts` | Ayuda al escribir fórmulas en la celda y en la barra: sugerencias de funciones (flechas, Tab/Enter, Escape), sintaxis de la función actual y F4 (relativa ↔ absoluta). Solo la muestra el campo que tiene el foco |
| `FileDialogs.tsx` | «Importar archivo» (con el informe de lo conservado y la comparación de fórmulas) y «Descargar» (XLSX, ODS, CSV, TSV); antes de descargar espera a que se guarden los cambios pendientes |
| `FormulaDialogs.tsx` + `useFunctions.ts` | «Insertar función» (búsqueda por nombre o descripción, categorías, recientes), «Comprobar errores» y «Precedentes y dependientes»; catálogo de funciones en memoria |
| `FindPanel.tsx` + `model/find.ts` | Buscar y reemplazar (Ctrl+F / Ctrl+H): panel que no bloquea la hoja, con pestañas, opciones, «Buscar todos» y el orden de «siguiente» / «anterior» |
| `SortDialog.tsx` + `model/sort.ts` | Ordenar: el diálogo «Ordenar» (niveles, por valores, color de celda o de fuente, listas personalizadas, opciones), la «Advertencia antes de ordenar» y la operación que se envía |
| `FilterMenu.tsx` + `model/filter.ts` | Filtrar: la ventana del botón de cada columna (ordenar, por valores con buscador, por condición, por color, borrar), alineada con su título o como hoja inferior en el teléfono; filas que oculta el filtro (la cuadrícula y la impresión las saltan), conteo de registros y las operaciones |
| `TableDialogs.tsx` + `model/tables.ts` + `model/tableStyleData.ts` | Tablas: el cuadro «Crear tabla» y «Cambiar el tamaño de la tabla», la galería de estilos con sus muestras, el aspecto de cada celda según el estilo y las opciones (en pantalla y en papel), las bandas entre lo que se ve y la lista de la fila de totales; el menú «Diseño de tabla» es un menú contextual de `Chrome.tsx` |
| `useDrawings.ts` + `DrawingLayer.tsx` + `DrawingPanels.tsx` + `model/drawings.ts` + `model/icons.ts` | Objetos de dibujo: el estado y el teclado de los objetos, la capa que los dibuja sobre las celdas con sus controladores (mover, tamaño, giro, extremos de una línea), el marco para dibujar y seleccionar, el editor de texto de una forma, las galerías de formas e íconos, el panel Formato y el panel de selección; el modelo calcula anclas, tamaños, alineaciones, grupos, orden y el trazo de cada forma |

Lo que no está disponible aparece desactivado con la etiqueta «Próximamente» (la interfaz nunca muestra
números de fase; la regla la vigila una prueba).

### 2.5 Motor de cálculo (Calculation Engine, Fase 2)

**Todo el cálculo ocurre en el servidor**: el navegador nunca calcula ni inventa un resultado (si una fórmula todavía
no tiene valor, la celda dice «Calculando…»). Archivos en `backend/app/sheets/calc/`:

| Archivo | Responsabilidad |
|---|---|
| `lexer.py` | Tokens que conservan el texto exacto: referencias A1 con `$`, hojas entre comillas (`'Mi hoja'!A1`), columnas y filas completas (`A:A`, `3:5`), referencias a tablas (`Tabla1[Monto]`, `[@Monto]`), nombres de función en español o inglés, separador `,` o `;` y coma decimal según la configuración regional del libro |
| `parser.py` | Análisis por precedencia (Pratt) con las reglas de Excel: `-2^2 = 4`, `2^3^2 = 64`, `%` posfijo, `&`, comparaciones |
| `rewrite.py` | Reescritura de referencias a nivel de tokens (copiar, rellenar, insertar/eliminar, mover, renombrar o eliminar hojas; renombrar tablas y columnas y escribir las referencias a tablas como celdas) sin reformatear el resto de la fórmula |
| `structured.py` | Referencias a tablas como Excel: leer cada forma (columnas y rangos de columnas, `#Todo`, `#Datos`, `#Encabezados`, `#Totales`, `@`/`#Esta fila`, también en inglés, con `'` que escapa corchetes), las celdas que lee según la tabla y la fila de la fórmula, y volver a escribirlas |
| `xl.py` | Reglas de Excel: códigos de error (`#DIV/0!`, `#VALUE!`, `#REF!`, `#NAME?`, `#NUM!`, `#N/A`), celda vacía, conversión de tipos, comparación a 15 cifras, fechas del sistema 1900 (incluido el 29/02/1900 que Excel considera válido) |
| `numfmt.py` | Formatos numéricos de Excel en el servidor (para TEXTO), con el redondeo de Excel |
| `evaluator.py` + `functions/` | Argumentos perezosos (SI no calcula la rama que no usa), referencias que se leen solo cuando una función las necesita, 191 funciones en 10 categorías (`functions/catalog.py` tiene la ayuda bilingüe de cada una) |
| `engine.py` | Grafo de dependencias en `sheet_formula_refs` y recálculo incremental |

**Recálculo:** después de cada lote se recalcula **solo** lo que depende de las celdas que cambiaron, en orden
topológico (Kahn); un cambio de formato no recalcula nada. Las funciones volátiles (HOY, AHORA, ALEATORIO,
ALEATORIO.ENTRE, INDIRECTO, DESREF) se recalculan en cada lote. Una referencia circular deja `#REF!` en las celdas del
ciclo (Google Sheets hace lo mismo; Excel muestra 0 con un aviso). En **modo manual** solo se calcula la celda editada;
sus dependientes esperan a «Calcular ahora» (F9). El libro guarda con qué versión del motor se calculó: si el motor
cambia, se recalcula completo al abrirlo.

**Límites:** 100,000 fórmulas evaluadas por lote (si un cambio afecta a más, el lote completo se rechaza sin cambios
con `sheet.recalc_too_large`) · un rango que lee una función puede tener hasta 1,000,000 de celdas con datos (más: `#NUM!`).

**Compatibilidad:** las fórmulas se guardan normalizadas (nombres en mayúsculas, como Excel) y en el idioma en que se
escribieron; los códigos de error se muestran como en Excel en español e inglés (`#DIV/0!`, `#N/A`…), con su
explicación en la interfaz.

### 2.6 Importar y exportar (Import & Export Engine, Fase 3)

Archivos en `backend/app/sheets/files/`:

| Archivo | Responsabilidad |
|---|---|
| `model.py` | `BookData`/`SheetData`: el libro leído de un archivo antes de guardarlo (lo comparten todos los formatos) y el informe |
| `xlsx_read.py` | XLSX y XLSM (sin sus macros) → `BookData`: valores, fórmulas, formatos (incluidos los colores del tema de Office con su aclarado/oscurecido), combinadas, anchos y altos, ocultas, inmovilizado, color de pestaña, hojas ocultas |
| `autofilter.py` | El filtro automático en XLSX (Fase 4, ver 2.11): leer el rango y los criterios de Excel, repartir las filas ocultas del archivo entre el filtro y las ocultas a mano, y escribirlo como lo guarda Excel |
| `odf_filter.py` | El filtro automático en ODS (Fase 4, ver 2.11): las condiciones de LibreOffice unidas con «y» y «o» ↔ un criterio por columna, y las filas que el archivo marca como filtradas |
| `xlsx_write.py` | Libro → XLSX con las fórmulas en el formato de Excel **y el resultado de cada una** (lo muestran las vistas previas que no calculan, como las del teléfono) |
| `formulas.py` | Traducción de fórmulas: al importar se quitan los prefijos `_xlfn.`/`_xlws.`; al exportar se pasan al inglés, con `,`, punto decimal y `_xlfn.` en las funciones de Excel 2010 o posteriores; nombres de hoja recortados a 31 caracteres (límite de Excel) y referencias renombradas |
| `delimited.py` | CSV/TSV: importar como si se escribiera en cada celda; exportar los valores como se ven |
| `ods_read.py` / `ods_write.py` | ODS (LibreOffice, OpenOffice): lectura en *streaming* (las filas y columnas repetidas vacías no se expanden) y escritura como texto fila por fila; mismos elementos que XLSX, con fechas y horas como tales |
| `odf_formulas.py` | OpenFormula ↔ REQUIEM: referencias `[.A1:.B2]`, `[$'Hoja'.A1]`, `;`, `TRUE()`/`FALSE()` y el prefijo `COM.MICROSOFT.` de 20 funciones (lista tomada de cómo las guarda LibreOffice al convertir los casos de las 190 funciones) |
| `odf_numfmt.py` | Formatos numéricos: códigos de Excel ↔ estilos de número de ODS (números, miles, escala, científico, porcentaje, moneda, fechas, horas, horas acumuladas, AM/PM, texto, secciones para negativos y cero, colores básicos) |
| `xml2003.py` | XML de Excel 2003 (SpreadsheetML) en ambos sentidos: fórmulas en notación F1C1 (`=SUM(R[-3]C:R[-1]C)`) ↔ A1, formatos (también los con nombre como «Short Date»), combinadas, anchos, altos, ocultas, inmovilizado, hojas ocultas y nombres |
| `xls_read.py` | `.xls` de Excel 97-2003 con xlrd: valores, fechas, formatos, fuentes, rellenos, bordes, combinadas, tamaños, ocultas y nombres; **sin fórmulas** (xlrd solo lee su resultado: el informe lo avisa siempre) |
| `html_read.py` / `html_write.py` | Páginas web: cada `<table>` es una hoja (combinadas, encabezados en negrita, estilos en línea; un texto que empieza con «=» nunca se vuelve fórmula); exportar la hoja como tabla con su formato, sin scripts, todo escapado |
| `table.py` / `data_write.py` | La hoja como datos con tipo (las fechas como fechas): JSON (registros) y SQL estándar (`CREATE TABLE` + `INSERT`, tipos por columna, comillas escapadas) |
| `service.py` | Detectar el formato por el contenido, importar a un libro nuevo (una transacción), comparar fórmulas y exportar |

**Formatos:** importar XLSX/XLSM, XLS, ODS, XML de Excel 2003, HTML, CSV, TSV y TXT; un archivo `.xls` se lee según lo
que realmente contiene (binario de Excel, página web, XML o texto separado por tabuladores, como lo descargan muchos
sistemas). Exportar el libro como XLSX, ODS o XML de Excel 2003, y la hoja actual como CSV, TSV, TXT, JSON, HTML o SQL.

**Importar** crea un libro nuevo (nombre = nombre del archivo). Después del recálculo con el motor de REQUIEM se compara
cada fórmula con el resultado que guardó la aplicación que creó el archivo: el informe dice cuántas coinciden, cuáles no
(con ambos resultados) y cuáles no se pudieron comparar (sin resultado guardado, volátiles o con funciones desconocidas).
También lista lo que no se importó: macros, gráficos de ODS y hojas de gráfico (los gráficos de XLSX sí, ver 2.23),
imágenes de los formatos que no son XLSX ni ODS (las de XLSX y ODS sí, con las formas de XLSX, ver 2.22), tablas dinámicas de ODS y las de XLSX que REQUIEM todavía no reproduce (las demás de XLSX sí, ver 2.24), tablas (llegan como celdas normales
y las fórmulas que las nombran muestran error hasta que se importen; ver 2.16), validaciones y formatos condicionales
de los formatos que no son XLSX ni ODS (los de XLSX y ODS sí se importan, ver 2.12 y 2.13), comentarios, hipervínculos a archivos o programas (los seguros sí se importan, ver 2.19), protección, filtros del XML de Excel 2003 (los de XLSX y ODS sí se importan, ver 2.11), configuración de impresión, grupos, nombres definidos ocultos o con
vínculos a otros libros, vínculos a otros libros, fuentes no disponibles, etc. Nada se descarta en silencio. Si un
nombre de hoja del archivo no es válido en REQUIEM y se cambia, las fórmulas, los nombres y los gráficos que la usaban
la siguen.

**Importar datos (al libro abierto):** Datos → Obtener datos / Importar datos agrega el archivo al libro que está
abierto, **como hojas nuevas** después de la actual (con formato, tamaños, combinadas, inmovilizado y nombres; si un
nombre de hoja ya existe se numera y las fórmulas del archivo lo siguen; un nombre definido que ya existe se conserva el
del libro y se avisa) o **en la celda seleccionada**, como si se pegara la primera hoja (las referencias relativas de
sus fórmulas se desplazan). Es un cambio más del libro: queda en el historial («Importación»), «Deshacer» lo quita y
«Rehacer» lo devuelve. Las entradas se escriben con el separador decimal y el orden de fecha del libro destino.
Cuenta como una importación del plan (`POST /api/workbooks/{id}/import`, multipart).

**Seguridad:** el formato se detecta por el contenido (la extensión solo tiene que coincidir); paquete OOXML real, sin
cifrar, con límite de entradas y de compresión (anti «zip bomb»); las macros nunca se ejecutan ni se guardan; no se
siguen vínculos externos; XML leído con expat ≥ 2.4 (protegido contra expansión de entidades). Al exportar CSV/TSV, un
texto que empieza con `=` `+` `-` `@` se escribe con apóstrofo (inyección de fórmulas), salvo los números con formato.

**Permisos y plan:** importar requiere `data.write` y cuenta como una importación del plan (el mismo límite mensual que
el módulo de Datos, verificado en el servidor); exportar requiere `data.read` (un Observador puede descargar) y no
consume el límite de exportaciones de reportes. Ambas acciones quedan en la auditoría (`workbook.import`,
`workbook.export`).

**Límites:** 10 MB por archivo (`MAX_UPLOAD_BYTES`), 100 MB descomprimido (`MAX_UNCOMPRESSED_BYTES`), 200 hojas,
200,000 celdas por hoja, 100,000 fórmulas recalculadas; exportar XLSX hasta 1,000,000 de celdas y CSV/TSV hasta
5,000,000 de campos.

**ODS:** el inmovilizado va en `settings.xml` (como lo guarda LibreOffice); los vínculos a otros archivos y los rangos
entre hojas distintas (3D) quedan `#REF!` con aviso; las macros de LibreOffice Basic se avisan y no se importan.

**Verificación independiente:** las pruebas abren el XLSX exportado con LibreOffice (instalado en el entorno), que lo
recalcula con su propio motor y lo guarda; al importarlo de vuelta, todas las fórmulas coinciden. Además, los 359 casos
de funciones se calculan en LibreOffice: coinciden todos salvo diferencias documentadas en la prueba (LibreOffice se
aparta de Excel en `0^0`, MROUND con signos distintos, el 29/02/1900, CONTAR.SI con texto…; exporta otros códigos de
error; su perfil está en inglés; su versión 24.2 no tiene BUSCARX/COINCIDIRX). Con ODS: LibreOffice abre nuestro ODS
y lo recalcula igual; un ODS escrito por LibreOffice se importa con formatos, fechas y combinadas, y los 359 casos
guardados por LibreOffice en OpenFormula dan en REQUIEM lo mismo salvo las mismas diferencias documentadas. Si
LibreOffice no está instalado, esas pruebas se omiten. (LibreOffice sin pantalla no aplica el inmovilizado de
`settings.xml`; esa parte la prueba la ida y vuelta con REQUIEM.)

### 2.7 Nombres definidos (Fase 3, migración `0021_spreadsheet_names`)

Un nombre (como `Ventas` o `TasaIVA`) vale para todo el libro o solo para una hoja; el de la hoja gana al del libro,
como en Excel. Se guardan con el libro (`workbooks.names`, JSON: nombre, ámbito, definición y comentario).

| Pieza | Dónde | Qué hace |
|---|---|---|
| Operaciones `name_put`, `name_delete`, `names_restore` | `ops.py` | Crear, cambiar o renombrar y eliminar, con validación en el servidor (reglas de Excel: letra o `_` al inicio, sin espacios, que no parezca celda ni R1C1 ni lógico; máximo 1,000 por libro) y **deshacer/rehacer exactos** |
| Definición | `ops.qualify` | Se guarda con `=`, con la hoja en cada referencia y referencias fijas (`='Hoja 1'!$A$1:$A$3`): un nombre siempre apunta a las mismas celdas, se use donde se use |
| Evaluación | `evaluator.py` | Un nombre se evalúa con su definición; un rango con nombre es una referencia (sirve en SUMA, INDICE, FILAS…); un nombre que se usa a sí mismo da `#REF!`; uno inexistente, `#NAME?` |
| Dependencias | `engine.py` + `sheet_formulas.names` (índice GIN) | Cada fórmula guarda los nombres que usa (también los anidados) y los rangos a los que llega por ellos: cambiar una celda del rango o la definición recalcula solo a quien lo usa |
| Cambios de estructura | `ops._rewrite_names` | Insertar/eliminar filas y columnas, renombrar hojas y cortar/pegar ajustan las definiciones (como Excel); eliminar una hoja quita los nombres de esa hoja y deja `#REF!` en los que apuntaban a ella; todo se deshace exacto |
| Renombrar | `ops._rename_in_formulas` | Cambia el nombre también en las fórmulas que lo usaban y en otras definiciones (respetando qué nombre vale en cada hoja) |
| Archivos | `files/` | XLSX: nombres del libro y de hoja (`localSheetId`) con comentario. ODS: `table:named-range` y `table:named-expression` del libro y de hoja (también las expresiones que LibreOffice guarda sin `of:=`). Los ocultos o con vínculos a otros libros se informan y no se importan |
| Interfaz | `NameDialogs.tsx`, `model/names.ts` | Administrador de nombres (buscar, ir al rango, editar, eliminar con confirmación) y «Definir nombre» con la selección como «Se refiere a»; el cuadro de nombres lleva a un nombre y, como en Excel, **escribir un nombre nuevo ahí lo define para la selección**; las sugerencias al escribir una fórmula incluyen los nombres; «Rastrear precedentes» muestra los rangos a los que se llega por un nombre |

### 2.8 Configuración de página e impresión (Fase 3, migración `0022_spreadsheet_page_setup`)

Cada hoja guarda su **Diseño de página** (`workbook_sheets.page_setup`, solo lo distinto a lo predeterminado;
`app/sheets/page.py`): orientación, papel (Carta, Oficio, Tabloide, A3, A4, A5), márgenes en pulgadas (en la pantalla,
en cm), escala o «ajustar a N páginas de ancho por M de alto», área de impresión, filas y columnas que se repiten,
encabezado y pie (izquierda, centro, derecha) con los códigos de Excel (`&P` página, `&N` total, `&D` fecha, `&T` hora,
`&A` hoja, `&F` libro), líneas de cuadrícula, encabezados de filas y columnas, centrado y saltos de página manuales.

- Es una operación más (`page_setup`) con deshacer, que queda en el historial («Diseño de página»). Insertar o eliminar
  filas y columnas mueve el área, los títulos y los saltos como Excel; duplicar la hoja copia la configuración.
- Viaja en XLSX en ambos sentidos (Excel y LibreOffice la usan al imprimir; LibreOffice la conserva al guardar).
- **Imprimir y PDF los hace el navegador**, sin servicios externos: `model/print.ts` reparte el área (o de A1 a la
  última celda con datos) en páginas como Excel (hacia abajo y luego a la derecha, con la escala o el ajuste, los
  títulos repetidos y los saltos manuales); `PrintDialogs.tsx` muestra la vista previa con las páginas reales y, al
  imprimir, entrega al navegador solo esas páginas en su tamaño real (`@page` con el papel elegido). «Guardar como PDF»
  del navegador produce el PDF; Exportar → PDF abre esta misma vista previa.
- Menús: Archivo → Imprimir / Vista previa; Diseño de página → Márgenes, Orientación, Tamaño, Escala, Ajustar a
  página (abren «Configurar página»), Área de impresión (la selección, como Excel) y Saltos de página (empieza una
  página en la celda activa); Insertar → Encabezado / Pie de página; Vista → Normal, Vista de impresión (la vista
  previa) y Vista previa de saltos de página (dibuja en la hoja el área y dónde empieza cada página; los saltos
  manuales con línea continua).

### 2.9 Buscar y reemplazar (Fase 4)

Inicio → Buscar (Ctrl+F) y Reemplazar (Ctrl+H) abren un **panel que no bloquea la hoja** (se puede seguir eligiendo
celdas), con pestañas «Buscar» / «Reemplazar» y, en «Opciones», lo mismo que Excel: dentro de la hoja, la selección (la
que había al abrir el panel) o el libro; por filas o por columnas; buscar en fórmulas (lo escrito) o en valores (lo que
se ve, con su formato); coincidir mayúsculas y minúsculas; coincidir con el contenido de toda la celda. Al cerrarlo
recuerda lo último que se buscó.

- **Se busca en el servidor** (`app/sheets/search.py`, `POST …/find`): toda la hoja o el libro, no solo lo que el
  navegador tiene cargado. Las coincidencias llegan en orden (hoja por hoja en el orden de las pestañas; las hojas
  ocultas no se revisan, como en Excel) y «Buscar siguiente» / «Anterior» van a la que sigue o precede a la celda activa
  y dan la vuelta al final. Hasta 5,000 coincidencias por búsqueda y 500,000 celdas revisadas (en un libro más grande la
  respuesta lo dice y sugiere buscar en una hoja o selección).
- **Comodines de Excel:** `?` un carácter, `*` varios (incluso ninguno), `~` delante de `?`, `*` o `~` para buscarlos tal
  cual. El `*` toma todo lo que puede (`(*)` quita del primer «(» al último «)»). La coincidencia no usa expresiones
  regulares con `.*`: el patrón se parte en tramos de largo fijo y cada uno se busca por separado, así que ningún patrón
  se vuelve lento (una prueba lo mide con celdas de 32,767 caracteres). Los acentos cuentan («e» no encuentra «é»).
- **Reemplazar es una operación más** (`replace`, con deshacer y en el historial): como Excel, cambia solo lo escrito
  (textos y fórmulas). Cada celda se vuelve a interpretar como si se escribiera (un número sigue siendo número, una
  fórmula se recalcula), el apóstrofo inicial se conserva y **una fórmula que se podía leer no se deja rota**: esa celda
  se salta y el panel lo avisa. «Reemplazar» cambia solo la coincidencia de la celda activa y pasa a la siguiente;
  «Reemplazar todos», todas las de la hoja, la selección o el libro (sin hojas ocultas). Sin coincidencias no hay
  cambio: la revisión no sube y no queda nada en el historial. El Observador puede buscar pero no reemplazar.

### 2.10 Ordenar (Fase 4)

Datos → «Ordenar de A a Z», «Ordenar de Z a A» y «Ordenar» (también en Inicio y en el menú contextual de la celda),
como en Excel. Lo calcula el servidor (`app/sheets/sorting.py` y la operación `sort`); la interfaz solo arma el pedido.

- **Qué se ordena.** Con una sola celda elegida se ordena el **bloque de datos que la rodea** (la «región actual» de
  Excel: crece mientras haya celdas con contenido al lado, también en diagonal) por la columna de esa celda, y la
  selección no cambia. Con un rango elegido se ordena ese rango; si hay datos a sus lados aparece la **«Advertencia
  antes de ordenar»**: ampliar la selección o seguir solo con ella. `GET …/region` devuelve el rango, si tiene
  encabezados, sus títulos, el tipo de cada columna (texto, número o fecha) y los colores que hay en cada una.
  Las columnas o filas completas se recortan a lo que tiene datos.
- **Encabezados.** Se adivinan como Excel: la primera fila es texto y debajo hay otro tipo de dato, o tiene un formato
  propio (negrita, cursiva, color, relleno, tamaño, fuente o borde inferior) que casi no aparece abajo. En el diálogo se
  puede cambiar («Mis datos tienen encabezados») y las columnas se nombran por su título.
- **Orden de Excel.** De A a Z: números < texto < lógicos (FALSO < VERDADERO) < errores, y las **vacías siempre al final**
  (también de Z a A). El texto se compara carácter por carácter («A100» antes que «A11»); los acentos y las mayúsculas
  solo desempatan (las mayúsculas, solo con «Distinguir mayúsculas y minúsculas», y entonces van después de las
  minúsculas); el apóstrofo y el guion casi no cuentan; en libros en español la **ñ** va entre la n y la o. El orden es
  estable: lo que empata conserva su orden.
- **Niveles.** Hasta 64 («Ordenar por», «Luego por»…), cada uno por valores, color de celda o color de fuente (ese color
  arriba o abajo) o con una **lista personalizada** (días y meses en español o en inglés, o una escrita a mano; lo que no
  está en la lista va después, en orden normal). También de izquierda a derecha (ordena columnas, sin fila de
  encabezados). Un nivel repetido se avisa en el diálogo antes de enviar.
- **Lo que viaja con cada fila.** Valores, formato y fórmulas. Una fórmula se mueve como al copiar (sus referencias
  relativas se desplazan, como en Excel) y las fórmulas de fuera que leían el rango se recalculan. Las filas o columnas
  ocultas se quedan en su lugar. Un rango con celdas combinadas no se ordena (se explica por qué).
- **Deshacer exacto.** La inversa es una operación `permute` compacta (de dónde a dónde vuelve cada fila) más las
  fórmulas que no se pueden reconstruir moviéndolas de regreso (por ejemplo, una que quedó en `#REF!`). Si ya estaba en
  orden no hay cambio: la revisión no sube y no queda en el historial (el aviso dice «Ya estaba en orden»).
- **Tamaño.** Hasta 200,000 celdas con contenido por ordenamiento. Si un cambio toca más de 10,000 celdas de una hoja,
  la respuesta no las manda una por una: el navegador vuelve a leer lo que se ve.

### 2.11 Filtrar (Fase 4, migración `0023_spreadsheet_filter`)

Datos → «Filtrar» (Ctrl+Shift+L; también en Inicio y en el menú contextual de la celda), «Borrar filtro» y «Volver a
aplicar», como el filtro automático de Excel: **uno por hoja**, guardado en `workbook_sheets.auto_filter` (rango,
criterio de cada columna y filas que oculta). El servidor decide qué se oculta (`app/sheets/filtering.py`); la
interfaz dibuja los botones y la ventana.

- **Rango.** Con una celda elegida, el filtro toma el bloque de datos que la rodea (como Ordenar); con solo la fila de
  títulos elegida, baja hasta donde llegan los datos. La primera fila son los títulos: cada una recibe un **botón**
  (Alt+↓ desde el título también lo abre) que muestra un embudo cuando su columna filtra.
- **La ventana de una columna.** Ordenar ese rango por la columna (sin los títulos), borrar el filtro de la columna y
  filtrar **por valores** (lista con buscador, «(Seleccionar todo)», «(Vacías)» y cuántas veces aparece cada uno; solo
  los valores de las filas que pasan las otras columnas, como Excel), **por condición** (de texto: es igual, comienza,
  termina, contiene y sus contrarias, con comodines `?` `*` `~`; de número: mayor, menor, entre, 10 mejores o
  inferiores por elementos o por ciento, superior o inferior al promedio; de fecha: antes, después, entre, hoy, esta
  semana, el mes pasado, en lo que va del año, un trimestre o un mes de cualquier año; dos condiciones unidas con Y/O)
  o **por color** de relleno o de fuente. Las condiciones que se ofrecen dependen de lo que más hay en la columna.
- **Cómo se decide.** Una fila se ve si cumple el criterio de **todas** las columnas. Los textos se comparan sin
  mayúsculas y con el orden del idioma del libro; los números escritos en la condición se interpretan como al
  escribirlos en una celda (`$1,200`, `15%`, fechas día/mes); las fechas se comparan por día; «no es igual a» y
  «no contiene» dejan ver las vacías y «es igual a» sin valor elige las vacías. «Hoy» y los periodos usan la zona
  horaria del libro (la semana empieza en domingo, como Excel).
- **Filas ocultas.** Las que oculta el filtro se guardan aparte de las ocultas a mano: quitar el filtro no muestra las
  que el usuario ocultó, y «Mostrar filas» también las quita del filtro. Los números de fila se ven en azul mientras se
  filtra, la barra de estado dice «X de Y registros» y la suma, el promedio y el recuento de la selección no cuentan
  lo oculto. La impresión las salta.
- **Lo visible, como Excel.** Con filas ocultas por el filtro, «Borrar» (contenido, formato o todo) y dar formato solo
  cambian las que se ven, y «Eliminar filas» quita solo las visibles (en tramos, de abajo hacia arriba). Ordenar deja
  las filas ocultas en su lugar.
- **Cuándo se vuelve a filtrar.** Como en Excel, cambiar los datos no vuelve a filtrar solo: «Volver a aplicar» (o
  cambiar el criterio de una columna) lo hace, y el rango crece con las filas nuevas pegadas debajo. Insertar o
  eliminar filas y columnas mueve el filtro; eliminar la fila de títulos o todas sus columnas lo quita.
- **Deshacer.** Activar, quitar, cada criterio, borrar y volver a aplicar son cambios con deshacer exacto
  (`filter_restore` devuelve el estado anterior completo) y quedan en el historial como «Filtro». Quien solo puede ver
  el libro ve los botones y lo filtrado, pero no puede cambiarlo.
- **En XLSX** (`app/sheets/files/autofilter.py`). Al importar llegan el rango y el criterio de cada columna, traducidos
  de Excel: por valores (también las fechas que Excel guarda agrupadas por año, mes o día), condiciones (las de texto
  vienen como «es igual» o «no es igual» con comodines; las fechas, como número de serie, se guardan en ISO para que
  valgan con cualquier orden de día y mes; «vacías» y los números con punto decimal se adaptan al libro), 10 mejores,
  promedio, periodos y color de relleno o de fuente. Excel guarda las filas ocultas sin decir cuáles ocultó el filtro:
  ya con las celdas calculadas, las que el criterio también oculta son del filtro y las demás quedan ocultas a mano,
  así que la hoja se ve igual que en Excel. Un criterio por ícono se avisa (sus filas siguen ocultas y se muestran
  con «Mostrar filas»). Al importar como hojas nuevas el filtro viene con la hoja (y con su deshacer); en la celda
  seleccionada se traen las celdas sin el filtro, como al pegar. Al exportar se escribe lo mismo que Excel: el rango
  (y el nombre oculto `_FilterDatabase`), los criterios, los colores como formato diferencial y, con las ocultas a mano,
  las filas que oculta el filtro. Comprobado con archivos como los guarda Excel y con LibreOffice, que abre el filtro y
  lo vuelve a guardar igual.
- **En ODS** (`app/sheets/files/odf_filter.py`). LibreOffice guarda el filtro como un rango de base de datos con
  botones y sus condiciones unidas con «y» y «o» («y» va antes que «o»). Al importar, esa lista se pasa a suma de
  productos y de ella sale el criterio de cada columna: lo común a todos los productos va con «y» y lo demás tiene que
  ser una «o» dentro de una columna (dos condiciones, o valores elegidos con o sin vacías; también como los guardaban
  las versiones viejas, varias «es igual a» seguidas). Las fechas elegidas llegan en ISO y se vuelven las fechas de la
  columna. ODS sí dice qué filas oculta el filtro (`table:visibility="filter"`) y cuáles están ocultas a mano
  (`"collapse"`): se respetan tal cual. Una «o» entre columnas distintas, una expresión regular o un filtro estándar
  sin botones no existen en REQUIEM: se avisa y las filas filtradas siguen así (el filtro avanzado sí: ver 2.17). Al exportar se escribe como lo escribe LibreOffice:
  una columna con «o» se reparte entre las demás, los valores elegidos como lista, los colores como color de fondo o
  de texto y las filas filtradas aparte de las ocultas a mano; el libro declara comparaciones sin distinguir
  mayúsculas y comodines `*` `?`, como Excel (sin esa declaración ODS supone expresiones regulares, también en
  CONTAR.SI y BUSCARV). Comprobado con LibreOffice en ambos sentidos.

### 2.12 Validación de datos (Fase 4, migración `0024_spreadsheet_validation`)

Datos → «Validación de datos», «Rodear con un círculo datos no válidos», «Borrar círculos de validación» y la lista
desplegable (Alt+↓), como Excel. Cada hoja guarda sus reglas en `workbook_sheets.validations`, cada una con los rangos
donde vale (`app/sheets/validation.py`); el servidor revisa lo que se escribe y la interfaz dibuja el cuadro, la flecha
de la lista, el mensaje de entrada, los avisos y los círculos (`ValidationDialogs.tsx`, `model/validation.ts`).

- **El cuadro.** Configuración (permitir cualquier valor, número entero, decimal, lista, fecha, hora, longitud del
  texto o personalizada; entre, no está entre, igual, no igual, mayor, menor, mayor o igual y menor o igual; «Omitir
  blancos» y «Celda con lista desplegable»), Mensaje de entrada (título de hasta 32 caracteres y mensaje de hasta 255)
  y Mensaje de error (Detener, Advertencia o Información; título de 32 y mensaje de 225), con los mismos límites y
  errores que Excel. Los límites se escriben como en una celda del libro (separador decimal, orden de día y mes) o
  como fórmula con «=». Una lista se escribe a mano (elementos separados por «,» o, con coma decimal, «;»; hasta 255
  caracteres) o toma sus elementos de una fila o columna (referencia, nombre o fórmula). Al elegir celdas con y sin
  regla, o con reglas distintas, pregunta si se amplía o se reemplaza; «Aplicar estos cambios a otras celdas con la
  misma configuración» cambia la regla en todas sus celdas y «Borrar todos» la quita. Una celda tiene a lo sumo una
  regla; hasta 500 reglas y 2,000 rangos por hoja.
- **Fórmulas relativas.** Se escriben desde la celda activa (el cuadro lo dice) y se guardan desde el ancla de la
  regla (la esquina superior izquierda de su primer rango, como en los archivos de Excel); en cada celda se mueven
  como al copiar la fórmula, dando la vuelta a la hoja como Excel.
- **Qué se revisa.** Como en Excel, solo lo que se escribe (editor, barra de fórmulas o lista desplegable): pegar,
  rellenar, reemplazar, ordenar e importar no revisan. Una fórmula vale por su resultado; las listas comparan sin
  mayúsculas y con lo que se ve en sus celdas. «Detener» no deja guardar (Reintentar vuelve a la celda con lo escrito
  o Cancelar); «Advertencia» pregunta «¿Desea continuar?»; «Información» deja guardar con Aceptar. Sin el mensaje de
  error se acepta cualquier valor. Lo decide el servidor (`set_cells` con `check`: «all» revisa todo y «stop», después
  de que la persona aceptó una advertencia, solo lo que tiene «Detener»), así que el navegador no puede saltarse una
  regla. Si se pide deshacer antes de que el servidor responda, se espera a esa respuesta y se deshace ese cambio.
- **La lista desplegable** (la flecha junto a la celda activa o Alt+↓) muestra los elementos como se ven, con los
  vacíos de en medio, hasta 10,000; elegir uno escribe un valor que siempre está en la lista (el exacto cuando lo que
  se ve no lo es, como 3.14 de 3.14159).
- **Rodear con un círculo datos no válidos** marca las celdas con datos que no cumplen su regla (revisa hasta 50,000
  celdas con datos y marca hasta 1,000); el círculo de una celda se quita al corregirla y «Borrar círculos de
  validación» los quita todos.
- **Las reglas viajan con sus celdas.** Insertar y eliminar filas y columnas, copiar y pegar (pegar valores no toca
  la regla; pegar una celda sin regla se la quita), rellenar (extiende la regla), cortar y mover, duplicar hojas y
  libros: las reglas se mueven como en Excel y sus fórmulas se ajustan como las de las celdas, también al renombrar o
  eliminar la hoja que leen (`#REF!`). «Borrar todo» también quita la regla (como `Range.Clear` de Excel; con el
  filtro, solo en las filas que se ven); borrar el contenido (Supr) o los formatos no. Todo con deshacer exacto
  (`validation_restore`) y en el historial. Quien solo puede ver el libro ve las reglas, pero no puede cambiarlas.
- **En XLSX** (`app/sheets/files/validations.py`). Al importar, las reglas se leen del XML de cada hoja (openpyxl
  pierde el orden de los rangos, del que depende desde qué celda están escritas las fórmulas, y descarta la extensión
  `x14` donde Excel 2010+ guarda las listas que leen otra hoja). Fechas y horas pasan de número de serie a como se
  escriben en el libro (también con el sistema de fechas 1904 de Mac); un límite que no cabe en su tipo (5,5 en un
  entero) va como fórmula; los mensajes más largos de lo que admite Excel se recortan y se avisa. Cada regla se revisa
  igual que las del cuadro: la que lee otro libro o no cumple se avisa y no se importa. Al exportar se escribe como
  Excel, con las fórmulas escritas desde el primer rango que openpyxl pone en `sqref`; una lista escrita a mano con
  un elemento que lleva coma, o un límite de más de 255 caracteres, no se puede escribir en XLSX y esa regla se omite.
  Comprobado con archivos como los guardan Excel y LibreOffice (que escribe `true`/`false` y `type="none"`).
- **En ODS** (`app/sheets/files/odf_validations.py`). LibreOffice guarda las reglas antes de las hojas
  (`table:content-validations`), con una condición como `of:cell-content-is-whole-number() and
  cell-content-is-between(1,10)`, `of:cell-content-is-in-list("a";"b")` o `of:is-true-formula(…)`, y cada celda nombra
  la suya (también las combinadas). Al importar se juntan las celdas de cada regla en rangos; al exportar se escriben
  así, con las filas vacías con regla repetidas (una columna completa no escribe un millón de filas). Una regla con
  macro en lugar del mensaje de error queda como «Detener»; una lista que LibreOffice muestra ordenada se muestra como
  está escrita. Comprobado con LibreOffice en ambos sentidos (abre el XLSX y el ODS de REQUIEM y REQUIEM lee lo que
  guarda).
- **Importar en el libro abierto.** Como hojas nuevas, las reglas vienen con sus hojas (y las fórmulas siguen a las
  hojas que entraron con otro nombre); en la celda seleccionada se traen las celdas sin sus reglas, como al pegar, y
  se avisa.

### 2.13 Formato condicional (Fase 4, migración `0025_spreadsheet_cond_formats`)

Inicio → «Formato condicional», como Excel: resaltar reglas de celdas, reglas superiores e inferiores, barras de
datos, escalas de color, conjuntos de iconos, nueva regla, borrar reglas y administrar reglas. Cada hoja guarda sus
reglas en `workbook_sheets.cond_formats`, en orden de prioridad (`app/sheets/condformat.py`); el servidor calcula cómo
se ve cada bloque visible y la interfaz lo dibuja (`CondFormatMenu.tsx`, `CondRuleDialog.tsx`, `CondManager.tsx`,
`CondIcons.tsx`, `useCondMarks.ts`, `model/condformat.ts`).

- **Tipos de regla.** Valor de la celda (entre, no está entre, igual, distinto, mayor, menor, mayor o igual y menor o
  igual; con números, textos, fechas o fórmulas); texto que contiene, no contiene, comienza o termina con (con los
  comodines de HALLAR); fechas (ayer, hoy, mañana, los últimos 7 días, semana y mes pasados, actuales y próximos);
  celdas en blanco o sin espacios en blanco, con errores o sin errores; duplicados y únicos; superiores e inferiores
  (N elementos o N %, hasta 1,000); por encima o por debajo del promedio (también «o igual», y a 1, 2 o 3
  desviaciones estándar); fórmula; escalas de 2 y 3 colores; barras de datos (degradado o sólido, color de los
  negativos, eje automático, en el punto medio o sin eje, «Mostrar solo la barra»); y 20 conjuntos de iconos
  (umbrales por número, porcentaje, percentil o fórmula, con «>=» o «>», «Invertir criterio de ordenación de icono» y
  «Mostrar icono únicamente»).
- **Prioridad, como Excel.** Se aplican todas las reglas que se cumplen; si dos dan el mismo formato (por ejemplo, el
  relleno), gana la de más prioridad, y «Detener si es verdad» corta las siguientes en esa celda. El formato de una
  regla se suma al de la celda: fuente (negrita, cursiva, subrayado simple o doble, tachado, color), relleno, bordes y
  formato de número; un «no» explícito (sin negrita) también cuenta. La regla nueva queda primero.
- **Reglas rápidas y galerías.** Mayor que…, Menor que…, Entre…, Es igual a…, Texto que contiene…, Una fecha…, Valores
  duplicados…, 10 superiores / inferiores (también en %) y por encima o por debajo del promedio, con los seis formatos
  predefinidos de Excel o uno personalizado; galerías de barras (degradado y sólido), 12 escalas y 20 conjuntos de
  iconos dibujados por REQUIEM, que se aplican al momento.
- **Administrar reglas.** De la selección actual o de toda la hoja: orden de prioridad, «Se aplica a» (con «=», «$»,
  comas o punto y coma, como lo escribe Excel), «Detener si es verdad», duplicar, editar y eliminar. «Borrar reglas»
  quita las de las celdas seleccionadas o las de toda la hoja.
- **Fórmulas relativas.** Se escriben desde la celda activa y se guardan desde el ancla de la regla (la esquina
  superior izquierda de su primer rango), como en la validación de datos.
- **Lo calcula el servidor.** La cuadrícula pide por bloques (hasta 10,000 celdas por lectura) lo que queda en cada
  celda que se ve: el formato que se suma, la barra y el icono (`cond-formats/marks`). Las reglas que comparan con el
  resto de sus celdas (superiores e inferiores, promedio, duplicados, escalas, barras e iconos) miran todas las celdas
  de la regla, también las ocultas; la desviación estándar es la de una muestra (DESVEST.M) y los percentiles,
  PERCENTIL.INC, como en Excel.
- **Las reglas viajan con sus celdas.** Insertar y eliminar filas y columnas, copiar y pegar (pegar valores no toca las
  reglas), rellenar, cortar y mover, duplicar hojas y libros; sus fórmulas se ajustan como las de las celdas, también
  al renombrar o eliminar la hoja que leen (`#REF!`). «Borrar todo» quita las reglas de esas celdas (como en Excel);
  borrar el contenido o los formatos no. Todo con deshacer exacto (`cf_restore`) y en el historial. Hasta 500 reglas y
  2,000 rangos por hoja. Quien solo puede ver el libro ve el formato, pero no puede cambiar las reglas.
- **En XLSX** (`app/sheets/files/condformats.py`). Al importar, las reglas se leen del XML de cada hoja con sus
  formatos diferenciales (`dxf`) y en su orden de prioridad: openpyxl pierde el orden de los rangos (del que depende
  desde qué celda están escritas las fórmulas) y la extensión `x14` de Excel 2010+, donde van las barras de datos con
  eje, relleno sólido y color de los negativos, los iconos de estrellas, triángulos y cuadros, y las reglas que leen
  otra hoja. Cada regla se revisa igual que las del cuadro: la que lee otro libro, la de una tabla dinámica, la de
  iconos mezclados a mano o la que no cumple se avisa y no se importa. Al exportar se escriben como Excel, con las
  fórmulas desde el primer rango (arriba a la izquierda, el que usan Excel y LibreOffice) y, cuando hace falta, la
  extensión `x14` (las barras de datos siempre la llevan, como en Excel). Comprobado con un archivo como los de Excel
  365 y con LibreOffice en ambos sentidos.
- **En ODS** (`app/sheets/files/odf_condformats.py`). LibreOffice guarda las reglas al final de cada hoja
  (`calcext:conditional-formats`): condiciones como `>6`, `between(2;[.$L$1])`, `formula-is(…)`,
  `contains-text("…")`, `top-percent(2)` o `duplicate`, fechas, escalas, barras e iconos, con su estilo con nombre en
  `styles.xml`. Si el archivo no trae esa extensión (otros programas), se leen las condiciones de ODF 1.2 (`style:map`
  en el estilo de cada celda): las celdas con las mismas condiciones forman una regla por condición. Al exportar se
  escribe como LibreOffice; lo que LibreOffice no tiene va como lo que hace lo mismo: «celdas en blanco» como
  `LEN(TRIM(…))=0` (y vuelve como «celdas en blanco»), las desviaciones estándar como su fórmula e «Invertir» como un
  conjunto propio con los iconos al revés. Comprobado con LibreOffice en ambos sentidos (abre el XLSX y el ODS de
  REQUIEM y REQUIEM lee lo que guarda; lo que LibreOffice pierde está en las limitaciones).
- **Importar en el libro abierto.** Como hojas nuevas, las reglas vienen con sus hojas (y sus fórmulas siguen a las
  hojas que entraron con otro nombre); en la celda seleccionada se traen las celdas sin sus reglas, como al pegar, y
  se avisa.

### 2.14 Insertar y eliminar celdas (Fase 4)

Inicio → «Insertar celdas…» y «Eliminar celdas…» (también en el menú de la celda, con Ctrl++ y Ctrl+-), como Excel:
el diálogo ofrece desplazar las demás celdas hacia la derecha o hacia abajo (al eliminar, hacia la izquierda o hacia
arriba), o insertar o eliminar filas o columnas completas, y empieza con lo que propone Excel según la forma de la
selección (con más filas que columnas, hacia un lado; si no, hacia abajo o arriba). Con filas o columnas completas
seleccionadas se insertan o eliminan sin preguntar (`ShiftCellsDialog.tsx`, `shiftOps` en `commands.ts`).

- **En el servidor** (`insert_cells` / `delete_cells` con el rango y la dirección). Es el mismo motor que inserta o
  elimina filas y columnas, limitado a una franja: abajo o arriba solo se mueven las celdas de las columnas del
  rango; a la derecha o a la izquierda, las de sus filas (`_dims` con `band` en `app/sheets/ops.py`).
- **Lo que sigue a las celdas.** Las fórmulas de todas las hojas, los nombres definidos, las reglas de validación y de
  formato condicional (sus rangos y sus fórmulas) y el área de impresión se ajustan como en Excel: una referencia se
  mueve si cabe entera en las columnas (o filas) que se desplazan; si queda fuera o a medias, no cambia
  (`rw.insert`/`rw.delete` y `ranged.shift` con `band`). Al eliminar, lo que solo leía esas celdas queda `#REF!` y los
  rangos se encogen; al insertar dentro de un rango, crece. Las combinaciones y el filtro se mueven si están enteros
  en la franja. Los tamaños, lo oculto, lo inmovilizado, los títulos de impresión y los saltos no cambian.
- **Sin perder datos.** Si lo que baja (o se corre) pasa del final de la hoja, la hoja crece lo justo; si llegaría al
  máximo de Excel, no se hace. Partir una combinación o el rango del filtro tampoco se permite (como Excel), con un
  mensaje que dice qué seleccionar.
- Deshacer deja todo exactamente como estaba (también lo que había quedado en `#REF!`), y es un cambio de estructura:
  con otra persona editando a la vez, no se aplica sobre celdas que ya se movieron (`409`).

### 2.15 Subíndice, superíndice, orientación del texto y «Reducir hasta ajustar» (Fase 4)

Inicio → «Subíndice», «Superíndice», «Orientación del texto» y «Reducir hasta ajustar» (Orientación también en el
menú Formato). Son propiedades del formato de la celda, como en Excel («Formato de celdas › Fuente» y
«› Alineación»): el subíndice y el superíndice se aplican a toda la celda, no a una parte del texto.

- **Formato** (`app/sheets/styles.py`): `ts` (`sub` | `super`), `rot` (grados de -90 a 90; positivo hacia arriba,
  como Excel; 0 es «sin girar»), `vt` (texto vertical, letras una debajo de otra) y `sh` (reducir hasta ajustar).
  Girado y vertical son una sola propiedad en Excel (`textRotation`): al pedir uno se quita el otro, en el servidor y
  en la copia optimista del navegador (`model/style.ts`). Se validan como el resto del formato y se deshacen igual.
- **Diálogo «Orientación del texto»** (`OrientationDialog.tsx`): las opciones del botón de Excel (ángulo ascendente,
  ángulo descendente, texto vertical, girar hacia arriba, girar hacia abajo), «Otro ángulo» con los grados (enteros
  de -90 a 90; fuera de eso no se acepta) y una vista previa con la misma forma de dibujar que la hoja.
- **Cómo se dibuja** (`CellText.tsx` + `measure.ts`, compartidos por la cuadrícula y la impresión): el texto girado
  ocupa la caja que cubre ya girado (medida con la fuente de la hoja) y esa caja se alinea en la celda; con la
  alineación «General», el texto que sube (1° a 89°) y el de -90° van a la izquierda, y el que baja, el de 90° y el
  vertical, a la derecha: así lo muestra Excel y así lo fija LibreOffice al abrir un XLSX (comprobado con su PDF).
  «Reducir hasta ajustar» achica la letra hasta que el texto cabe a lo ancho (el girado, también a lo alto; el
  vertical, a lo alto); «Ajustar texto» tiene prioridad, como en Excel. El texto girado, vertical o reducido no
  invade las celdas vecinas. El ajuste automático de ancho y alto mide la caja girada.
- **Archivos.** XLSX: `vertAlign` de la fuente, `textRotation` (1 a 90 hacia arriba, 91 a 180 hacia abajo, 255
  vertical) y `shrinkToFit`. ODS: `style:text-position`, `style:rotation-angle` (en sentido antihorario; acepta
  `deg`, `rad` y `grad`), `style:direction="ttb"` y `style:shrink-to-fit`. XML de Excel 2003: `ss:VerticalAlign`,
  `ss:Rotate`, `ss:VerticalText` y `ss:ShrinkToFit`. Los `.xls` traen giro, vertical, reducir y sub/superíndice.
  HTML: `<sup>`/`<sub>`, el texto girado con `transform` y el vertical con `writing-mode`. Un ODS con texto de cabeza
  (más de 90°, que Excel y REQUIEM no tienen) se avisa y queda horizontal.

### 2.16 Tablas con formato (Fase 4, migración `0026_spreadsheet_tables`) — ✅

Las tablas de Excel («Dar formato como tabla» e «Insertar › Tabla») se construyen por partes. **Listas:** el modelo y
sus operaciones en el servidor, con todo lo que hace que la tabla siga a sus celdas; las referencias estructuradas
(`Tabla1[Monto]`, `[@Monto]`) con SUBTOTALES; y la interfaz: el cuadro «Crear tabla», la galería con los 60 estilos de
Excel, el dibujo del estilo en la cuadrícula y al imprimir, el menú «Diseño de tabla», la lista de funciones de la
fila de totales y «Convertir en rango» que conserva el aspecto; las tablas dentro de los XLSX, al importar y al
descargar; en los formatos sin tablas (ODS, XML de Excel 2003, HTML), el aspecto de la tabla en sus celdas; y el
filtro propio de cada tabla, con sus botones en los encabezados, en el servidor y en los archivos (el filtro
avanzado está en 2.17); y las segmentaciones de sus columnas (Diseño de tabla → Segmentaciones, ver 2.24), también
en XLSX; y «Quitar duplicados» (ver 2.31).

- **Modelo** (`app/sheets/tables.py`, columna `workbook_sheets.tables`). Cada tabla tiene un identificador, su nombre,
  su rango, si muestra la fila de encabezado y la de totales, su estilo (los 60 de Excel: `TableStyleLight1` a `21`,
  `TableStyleMedium1` a `28` y `TableStyleDark1` a `11`, o ninguno; por omisión `TableStyleMedium2`, como Excel), las
  opciones de estilo (filas con bandas, columnas con bandas, primera columna, última columna, botón de filtro) y sus
  columnas (nombre, función del total, rótulo y fórmula personalizada de la fila de totales).
- **Nombres, como Excel.** El de la tabla sigue las reglas de los nombres definidos y no puede repetirse entre las
  tablas ni con los nombres del libro, sin distinguir mayúsculas: `Tabla1`, `Tabla2`… (`Table1`… en un libro en
  inglés). Las columnas toman el texto de su encabezado; uno vacío se llama `Columna` y su posición (`Columna3`) y uno
  repetido lleva un número (`Monto2`). Un encabezado con fórmula o con número queda como texto fijo, como hace Excel.
  Escribir en el encabezado cambia el nombre de la columna (borrarlo la deja como `ColumnaN`).
- **Operaciones.** `table_add` crea la tabla: si el rango no tiene encabezados inserta una fila de encabezados
  desplazando hacia abajo solo las columnas de la tabla, y si solo se eligió una fila toma la de abajo como datos.
  `table_update` cambia el nombre, el estilo y sus opciones, el tamaño (el encabezado se queda en su fila y el rango
  nuevo debe tocar al anterior), los encabezados (al mostrarlos usa la fila de arriba si está vacía; si no, inserta
  celdas; al ocultarlos borra esa fila y recuerda los nombres) y la fila de totales (usa la fila de abajo si está
  libre; si no, inserta celdas. La primera vez escribe «Total» en la primera columna y `=SUBTOTALES(109,Tabla1[Monto])`
  en la última, o 103 —contar— si la columna no es numérica; en un libro en inglés `SUBTOTAL`, y con coma decimal el
  separador es «;». Al ocultarla recuerda el total, el rótulo o la fórmula de cada columna). `table_delete` convierte
  la tabla en un rango normal y, como Excel, deja su aspecto como formato de las celdas (ver «Convertir en rango»
  abajo). Todo con deshacer exacto y como cambio de estructura
  (`409` si otra persona movió celdas al mismo tiempo); el lote que no cambia nada no crea revisión.
- **La tabla sigue a sus celdas.** Insertar o eliminar filas, columnas o celdas la mueve, la agranda o la encoge (las
  columnas nuevas reciben su nombre y se escribe en su encabezado); eliminar la fila de encabezado o la de totales las
  oculta; eliminar todas sus filas de datos, o partirla al desplazar celdas, no se permite (como Excel). Cortar la
  tabla completa y pegarla la mueve, también a otra hoja; copiar o cortar solo una parte deja la tabla donde está (y
  si cambia su encabezado, su columna se renombra). Duplicar una hoja copia sus tablas con nombre nuevo (`Ventas_2`),
  duplicar el libro las conserva, y restaurar una hoja eliminada renombra las que chocarían. Cualquier cambio de un
  lote (escribir, pegar, reemplazar, deshacer) que toque el encabezado o la fila de totales los vuelve a leer al final.
- **Reglas en el servidor.** Hasta 200 tablas por hoja; una tabla no puede encimarse con otra, con celdas combinadas
  ni con el filtro de la hoja; dentro de una tabla no se combinan celdas ni se pone el filtro de la hoja (cada tabla
  tiene el suyo, como en Excel), y un nombre definido no puede llamarse como una tabla.
- **El filtro de cada tabla** (campo `autofilter` de la tabla: criterio de cada columna y filas que oculta). Como en
  Excel, cada tabla con encabezados y botón de filtro filtra sus filas de datos por su cuenta (la fila de totales no
  se filtra), con los mismos criterios, la misma lista «Por valores» (`GET …/filter/values?table=`) y el mismo motor
  que el filtro de la hoja (2.11). `filter_column` y `filter_apply` llevan el identificador de la tabla; deshacer usa
  `table_filter_restore` y queda en el historial como «Filtro». Las filas que oculta una tabla se suman a las del
  filtro de la hoja en todo lo que salta lo filtrado: SUBTOTALES 1 a 11, las bandas del estilo, ordenar, borrar y dar
  formato solo a lo visible, la impresión y la barra de estado. El filtro sigue a la tabla: insertar o eliminar filas
  y columnas mueve sus criterios y filas ocultas (eliminar una columna con criterio vuelve a filtrar con los demás;
  eliminar la fila de encabezado lo quita), cambiar el tamaño conserva los criterios de las columnas que quedan,
  cortar y pegar la tabla lo lleva consigo y duplicar la hoja lo copia; «Mostrar filas» también las quita del filtro
  de la tabla. Como Excel, quitar el botón de filtro o la fila de encabezado, o convertir en rango, quita el filtro y
  muestra sus filas. Una tabla sin botones rechaza criterios (`422 sheet.table_no_filter`).
- **Los botones de filtro en la pantalla** (`filtersOf` y `tableFilterOf` en `model/tables.ts`, `filteredRowsOf` en
  `model/filter.ts`). Como Excel, la tabla nueva trae un botón en cada encabezado (Alt+↓ desde el encabezado también
  lo abre), con la misma ventana que el filtro de la hoja: ordenar (solo las filas de datos; la fila de totales se
  queda abajo), por valores, por condición y por color. La cuadrícula dibuja los botones de todos los filtros a la vez
  (el de la hoja y el de cada tabla), los números de fila van en azul mientras una tabla filtra y la barra de estado
  dice «X de Y registros» del filtro de la celda activa (o del primero que filtra). Con la celda activa en una tabla,
  Datos → Filtrar (Ctrl+Shift+L) pone o quita sus botones, como la casilla «Botón de filtro» de Diseño de tabla
  (sin fila de encabezado se avisa: los botones van en ella), y «Borrar filtro» y «Volver a aplicar» son de la
  tabla. La suma de la barra de estado, dar formato y eliminar filas saltan las filas que oculta cualquier filtro.
- **Referencias estructuradas, como Excel** (`app/sheets/calc/structured.py`). Una fórmula nombra la tabla y sus
  partes: `Tabla1[Monto]` (los datos de la columna), `Tabla1[[Cantidad]:[Monto]]` (columnas seguidas),
  `Tabla1[#Todo]`, `[#Datos]`, `[#Encabezados]`, `[#Totales]` y las combinaciones que admite Excel
  (`[[#Encabezados];[#Datos]]`, `[[#Datos];[#Totales]]`), `Tabla1[@Monto]` o `[@Monto]` (la celda de esa columna en
  la fila de la fórmula) y el nombre solo (`SUMA(Tabla1)`: las filas de datos). Sin nombre de tabla es la tabla donde
  está la fórmula. Se aceptan las palabras en inglés (`#All`, `#Data`, `#Headers`, `#Totals`, `#This Row`); un nombre
  de columna con espacios o símbolos va entre corchetes (`[@[Precio $]]`) y `'` escapa corchetes, `#` y `'`. Al
  escribir, la tabla y la columna quedan con sus mayúsculas (`=suma(tabla1[monto])` → `=SUMA(Tabla1[Monto])`).
  Errores como Excel: una columna que no existe o una fila que la tabla no muestra (totales ocultos) da `#REF!`, y
  «esta fila» fuera de las filas de datos, `#VALUE!`.
- **Las fórmulas siguen a la tabla.** Cuando la tabla crece, se encoge o se mueve, las fórmulas que la nombran se
  recalculan con sus celdas nuevas (el nombre de la tabla entra al índice de dependencias igual que un nombre
  definido), y una fórmula escrita antes de crear la tabla empieza a funcionar con ella. Renombrar la tabla o cambiar
  el encabezado de una columna cambia el nombre en todas las fórmulas del libro y en los nombres definidos (con
  corchetes si el nombre nuevo los necesita). Convertir en rango escribe las referencias como celdas, como Excel:
  `Tabla1[Monto]` → `$C$2:$C$4` y `[@Cantidad]` → `$B5`. Copiar `[@Monto]` fuera de su tabla lo califica
  (`Tabla1[@Monto]`) y dentro se queda igual; en la copia de una hoja, las fórmulas leen las tablas de la copia
  (`Ventas_2`). Todo con deshacer exacto.
- **SUBTOTALES (SUBTOTAL).** Con los códigos 1 a 11 (PROMEDIO, CONTAR, CONTARA, MAX, MIN, PRODUCTO, DESVEST, DESVESTP,
  SUMA, VAR, VARP) no cuenta las filas que oculta un filtro (el de la hoja o el de cualquier tabla); con 101 a 111,
  tampoco las ocultas a mano. Nunca cuenta
  otras celdas con SUBTOTALES (para no sumar dos veces) y solo acepta referencias. Es volátil: se recalcula al filtrar
  u ocultar filas. Es la fórmula que pone la fila de totales.
- **Fuera de la celda.** INDIRECTO lee una referencia a una tabla escrita como texto (`INDIRECTO("Tabla1[Monto]")`).
  Las reglas de validación y de formato condicional rechazan las referencias a tablas, como Excel (con INDIRECTO sí
  se puede). «Rastrear precedentes» muestra cada referencia a una tabla con sus celdas, o «Tabla o columna
  inexistente». Al descargar en ODS o XML de Excel 2003, que no tienen tablas, esas referencias se escriben como
  celdas para que el archivo dé los mismos resultados (lo guardado en REQUIEM no cambia); en XLSX viajan como tablas.
- **Los 60 estilos** (`frontend/src/features/spreadsheet/model/tableStyleData.ts` y `backend/app/sheets/
  table_style_data.py`, generados; no se editan a mano). Vienen del estándar ECMA-376 (Office Open XML, parte 1:
  `presetTableStyles.xml`, el archivo que trae Apache POI con licencia Apache 2.0) y los escribe
  `scripts/table_styles.py` (TypeScript, y Python con `--python`), que solo lee ese XML, sin red ni dependencias. Los
  colores salen del tema de Office 2013+ con el mismo tinte que usa el importador de XLSX (`app/sheets/theme.py`, que
  también calcula el contraste de WCAG). Cada parte se aplica en el orden de Excel (toda la tabla, bandas de columnas
  y de filas, última y primera columna, encabezado y totales; la última que pone algo gana) y el formato propio de la
  celda va encima. Las bandas alternan entre las filas y columnas que se ven: al filtrar u ocultar se recalculan, como
  en Excel. Las líneas de adentro (`bh`, `bv`) se dibujan una sola vez entre dos celdas.
- **Pantalla y papel** (`tableLook` en `model/tables.ts`). REQUIEM trabaja sobre fondo oscuro: en la cuadrícula, el
  color de letra de un estilo se usa solo si contrasta al menos 3:1 con su relleno (o con la página, si la celda no
  tiene relleno); si no, queda el color automático. Las líneas que casi no se verían sobre el fondo oscuro (contraste
  menor que 1.6) se dibujan en gris claro. Al imprimir y en la vista previa se usan los colores exactos de Excel.
- **Crear.** «Insertar › Tabla» abre «Crear tabla» con lo que propone Excel: con una sola celda, la región de datos que
  la rodea; con varias, la selección (con columnas o filas completas, solo hasta donde hay datos), y si la primera fila
  parecen encabezados (se pregunta al servidor). El rango se escribe como Excel (`=$A$1:$C$7`, también con el nombre de
  la hoja) y el error del servidor aparece dentro del cuadro. El estilo por omisión es «Estilo de tabla medio 2».
- **Galería** («Inicio › Dar formato como tabla» y «Diseño de tabla › Estilos de tabla…»). Los 60 estilos en tres
  grupos (claros, medios y oscuros), cada muestra dibujada con sus colores reales y con las opciones de la tabla
  activa, con su nombre como en Excel y flechas para moverse. Dentro de una tabla cambia su estilo (la muestra actual
  queda marcada y «Ninguno» lo quita); afuera, después de elegir se pregunta dónde están los datos.
- **Diseño de tabla.** Con la celda activa en una tabla aparece al final de la barra el menú contextual «Diseño de
  tabla» (la pestaña de Excel): «Nombre de la tabla…» (las fórmulas cambian con el nombre), «Cambiar tamaño de la
  tabla…» (el cuadro dice la regla: los encabezados se quedan en su fila y el rango nuevo debe incluir parte de la
  tabla; con la fila de totales visible primero hay que quitarla), «Convertir en rango» (pide confirmación), las
  casillas de las opciones de estilo (fila de encabezado, fila de totales, filas con bandas, primera columna, última
  columna, columnas con bandas; `menuitemcheckbox` con su estado para lectores de pantalla) y «Estilos de tabla…».
  La casilla «Botón de filtro» pone o quita los botones de filtro de la tabla. «Resumir con tabla dinámica» crea una
  tabla dinámica de la tabla y «Segmentaciones» inserta segmentaciones de sus columnas (ver 2.24);
  «Quitar duplicados» usa las filas de datos de la tabla (ver 2.31).
- **Lista de la fila de totales.** Cada celda de la fila de totales muestra una flecha (y responde a Alt+↓) con las
  funciones de Excel: Ninguno, Promedio, Recuento, Contar números, Máx., Mín., Suma, Desvest y Var (escriben
  `=SUBTOTALES(101…110,Tabla1[Columna])`, en inglés `SUBTOTAL` y con «;» si el libro usa coma decimal) y «Más
  funciones…», que abre «Insertar función». La lista marca la función que tiene la celda, reconocida igual que en el
  servidor.
- **Convertir en rango conserva el aspecto** (`app/sheets/table_looks.py` y `_bake_table_look` en
  `app/sheets/ops.py`). Como Excel, el estilo de la tabla queda como formato de cada celda: rellenos y líneas con sus
  colores exactos, el color de letra con la regla de la pantalla (el texto negro sin relleno queda automático para que
  se lea sobre el fondo oscuro), las bandas según las filas que se veían y el formato propio de la celda encima.
  Deshacer regresa la tabla y el formato de antes. Una tabla de más de 50,000 celdas se convierte sin su estilo (para
  no pasar el límite de formato de un cambio) y el aviso lo dice.
- **Importar las tablas de un XLSX** (`app/sheets/files/xlsx_tables.py`, `Applier.adopt_tables` y `_place_tables` en
  `app/sheets/files/service.py`). Cada tabla del archivo (`xl/tables/tableN.xml`) llega como tabla de REQUIEM: nombre,
  rango, encabezados, fila de totales (también lo que recuerda cuando está oculta), estilo, opciones de estilo y botón
  de filtro. Pasa las mismas reglas que una tabla creada aquí; la que no las cumple (se encima con otra o con celdas
  combinadas, o el archivo está dañado) queda como celdas normales, sus fórmulas dan #REF! y el informe lo dice. Excel
  guarda «esta fila» como `Tabla1[[#This Row],[Monto]]`; se escribe como la muestra Excel, `[@Monto]` dentro de la
  tabla y `Tabla1[@Monto]` fuera. Un encabezado con número queda como texto fijo. El filtro de la tabla llega con
  sus criterios, traducidos igual que los del filtro de la hoja: de las filas ocultas del archivo, las que oculta el
  criterio de la tabla son de su filtro y las demás quedan ocultas a mano (`place_tables` en
  `app/sheets/files/autofilter.py`); un criterio que REQUIEM no tiene se avisa y sus filas siguen ocultas. Se avisa un
  estilo de tabla propio del libro (la tabla queda sin estilo). Al importar al libro abierto como hojas nuevas, una
  tabla cuyo nombre ya existe en el libro se renombra (`Ventas_2`) y las fórmulas del archivo la siguen; en la celda
  seleccionada se traen las celdas sin la tabla y sus referencias escritas como celdas (`[@Cantidad]` → `$B2`), como
  pega Excel en otro libro. LibreOffice conserva las tablas al guardar un XLSX, pero no su estilo: llegan sin estilo.
- **Descargar en XLSX con las tablas** (`xlsx_tables.write` y `rewrite.file_form`). Cada tabla se guarda como tabla de
  Excel: rango, encabezados (sin ellos, `headerRowCount="0"`), fila de totales con sus funciones, rótulos y fórmulas
  propias (también lo que recuerda oculta), estilo con sus opciones y el botón de filtro (que no cubre la fila de
  totales) con los criterios de cada columna, escritos como los del filtro de la hoja, y sus filas ocultas. Las
  fórmulas y los nombres definidos guardan las referencias como Excel en el archivo: siempre con el nombre de la tabla
  y en inglés (`[@Monto]` → `Tabla1[[#This Row],[Monto]]`, `#Totales` → `#Totals`, el nombre solo →
  `Tabla1[#Data]`); al abrirlo, Excel las muestra en su forma corta. El archivo lleva el tema de Office de Excel 2013
  en adelante (antes, el de 2007 que trae openpyxl), así los 60 estilos se ven en Excel con los mismos colores que en
  REQUIEM. Lo comprueba LibreOffice: calcula las referencias con su propio motor y da los mismos resultados, y abre
  el filtro de la tabla con sus criterios y sus filas ocultas (y lo vuelve a guardar igual).
- **Descargar en ODS, XML de Excel 2003 y HTML** (`_with_looks` en `app/sheets/files/service.py`, con
  `table_looks.looks(..., exact=True)`). Estos formatos no tienen tablas: cada tabla sale como celdas con el aspecto de
  su estilo, con los colores exactos (como al imprimir; también el color de letra que en la hoja oscura se deja
  automático) y el formato propio de la celda encima, como «Convertir en rango»; las bandas siguen a las filas que se
  ven. Sus referencias se escriben como celdas y las filas que ocultaba el filtro de una tabla salen ocultas a mano
  (estos formatos no guardan filtros de tabla). En el ODS cada tabla además es un rango de base de datos con su nombre
  (`table:database-range` con encabezados y datos, sin la fila de totales ni botones de filtro, que en un ODS son el
  filtro de la hoja): LibreOffice lo muestra en Datos → Seleccionar rango y, al guardar ese ODS como XLSX, lo escribe
  como tabla (sin estilo), que REQUIEM vuelve a leer como tabla. Al importar un ODS esos rangos con nombre no se
  vuelven tablas (no dicen si eran tabla ni su estilo): llegan como celdas con su formato. Hasta 200,000 celdas de
  tablas por descarga llevan el aspecto; una tabla que ya no cabe sale con el formato propio de sus celdas.

### 2.17 Filtro avanzado (Fase 4)

Datos → «Filtro avanzado» (Excel: Datos → Ordenar y filtrar → Avanzadas), con las reglas que documenta Microsoft. El
servidor decide qué filas pasan (`app/sheets/advanced_filter.py`) y la operación `advanced_filter` lo aplica
(`app/sheets/ops.py`); la interfaz es `AdvancedFilterDialog.tsx`.

- **El cuadro.** Rango de la lista (con una celda elegida trae el bloque que la rodea, o el del filtro avanzado que ya
  hay), rango de criterios (puede estar en otra hoja: `'Mis criterios'!A1:B3`), «Filtrar la lista en el mismo lugar» o
  «Copiar a otro lugar» (con el destino) y «Solo registros únicos». Los errores se explican junto al campo que los
  causa; si el destino de la copia tiene datos, el cuadro lo dice y el botón pasa a «Reemplazar».
- **Los criterios.** La primera fila son títulos de columnas de la lista (sin distinguir mayúsculas); cada fila de
  abajo es una alternativa (**o**) y las celdas de una misma fila se cumplen juntas (**y**); las celdas vacías no
  cuentan y una fila vacía deja pasar todo. Un texto sin operador es «comienza con» (`Dav` encuentra Davolio y David);
  `="=Davolio"` es exactamente igual; los operadores `=`, `<>`, `<`, `>`, `<=`, `>=` y los comodines `*` `?` `~`
  funcionan como en CONTAR.SI; un número es igualdad; un error solo encuentra el mismo error. **Criterio calculado:**
  una fórmula bajo un título vacío o que no es de la lista se evalúa en cada fila, escrita para la primera fila de
  datos (`=C7>PROMEDIO($C$7:$C$12)`). Un título que no existe en la lista, o una fórmula bajo un título de la lista,
  se rechaza con el título que falla.
- **En el mismo lugar.** Queda como el filtro de la hoja (uno por hoja, como Excel) pero **sin botones**; la barra de
  estado dice «X de Y registros». Cambiar los criterios no vuelve a filtrar solo: «Volver a aplicar» sí (la lista
  crece con las filas nuevas, sin tragarse los criterios si están justo debajo). «Borrar filtro» lo quita y muestra
  todo; «Filtrar» pone un filtro automático en su lugar. Insertar o eliminar filas y columnas mueve la lista y los
  criterios (también si están en otra hoja); si se elimina la fila de títulos de los criterios, o su hoja, el filtro
  sigue con sus filas ocultas pero ya no se puede volver a aplicar (se explica por qué).
- **Copiar a otro lugar.** Copia los títulos y las filas que pasan, con **valores y formato** (las fórmulas llegan como
  su resultado). Si el destino es una sola celda se copian todas las columnas; si es una fila de títulos, solo esas
  columnas y en ese orden (un título que no está en la lista se rechaza); si es un rango de varias filas y no cabe,
  se dice cuántas filas hacen falta. Borra el resultado anterior que esté justo ahí y no puede pisar la lista, los
  criterios ni una tabla. La lista puede estar en otra hoja (se copia a la hoja activa, como pide Excel).
- **Solo registros únicos.** Sin distinguir mayúsculas; en el lugar compara todas las columnas de la lista, al copiar
  solo las columnas copiadas.
- **Deshacer.** Aplicar, volver a aplicar y borrar quedan en el historial como «Filtro» (`filter_restore` devuelve el
  estado anterior completo); copiar queda como un cambio de celdas con deshacer exacto. Quien solo puede ver el libro
  ve el resultado pero no puede cambiarlo.
- **En XLSX** (`app/sheets/files/autofilter.py`). Como Excel: la hoja «en modo filtro» (`<sheetPr filterMode="1">`),
  sin `<autoFilter>`, la lista en el nombre oculto `_xlnm._FilterDatabase` y los criterios en `_xlnm.Criteria` (los dos
  de la hoja; el de criterios puede apuntar a otra) y las filas ocultas. Al importar, una hoja sin `<autoFilter>` con
  esos dos nombres trae su filtro avanzado: las filas ocultas dentro de la lista son del filtro y las de fuera quedan
  ocultas a mano. openpyxl descarta esos nombres al leer, así que se leen directamente de `workbook.xml`. Excel no
  guarda «Solo registros únicos» ni el destino de una copia (lo copiado ya son celdas). Comprobado con archivos como
  los guarda Excel y con LibreOffice, que vuelve a guardar los mismos nombres.
- **En ODS** (`app/sheets/files/odf_filter.py`). Como LibreOffice (Datos → Más filtros → Filtro avanzado): un rango de
  base de datos sin botones cuyo filtro dice dónde están los criterios (`table:condition-source-range-address`) y si
  muestra repetidos (`table:display-duplicates="false"`). Sus condiciones son la traducción de LibreOffice de las
  celdas de criterios (el operador al inicio o «=»; un criterio calculado o una fila vacía va como una condición que
  deja pasar todo), porque LibreOffice necesita al menos una para conservar el filtro; al volver a aplicarlo las lee
  otra vez del rango, igual que REQUIEM al importar. Un filtro avanzado de LibreOffice con «copiar a» no deja filtrada
  la lista; uno estándar sin botones se avisa (sus filas siguen ocultas). Comprobado con LibreOffice: abre el ODS con
  su filtro avanzado y lo vuelve a guardar en ODS y en XLSX con los nombres de Excel.
- **Diferencia con LibreOffice.** LibreOffice, con su opción por omisión, compara el texto de un criterio con la celda
  completa (`Dav` no encuentra Davolio), y al abrir un XLSX conserva los nombres pero no deja el filtro activo. REQUIEM
  sigue a Excel.

### 2.18 Estilos de celda (Fase 4)

Inicio → «Estilos de celda» (Excel: Inicio → Estilos → Estilos de celda). Los 47 estilos integrados de Excel salen
de `app/sheets/cell_styles.py`, que también escribe los mismos datos para la hoja (`model/cellStyleData.ts`, con
`model/cellStyles.ts`); la operación `cell_style` los aplica (`app/sheets/ops.py`) y la galería es
`CellStyleGallery.tsx`.

- **El catálogo.** Las definiciones del estándar ECMA-376 (`presetCellStyles.xml`) con los tres cambios que Excel hizo
  desde Office 2013 y que se ven en los archivos que guarda: «Título» sin negrita (18 pt, color 44546A), «Neutral»
  con texto 9C5700 y los «60 % - Énfasis» con texto negro. Los colores del tema son los de Office 2013–2022 con los
  mismos tintes que el estándar. Grupos como en Excel: Bueno, malo y neutral; Datos y modelo; Títulos y
  encabezados; Estilos de celda temáticos; Formato de número (Millares, Moneda, Porcentaje y sus variantes sin
  decimales).
- **Aplicar un estilo.** Cada estilo dice qué partes del formato incluye (número, alineación, fuente, borde,
  relleno): cambia solo esas —con lo que dice el estilo; lo que no dice vuelve a lo predeterminado— y deja las demás
  como estaban (por eso «Bueno» conserva el formato de número de la celda). «Normal» lo incluye todo: deja la celda
  sin formato. La celda recuerda su estilo (clave `cn`), como Excel, y la galería lo marca. Queda en el historial
  como «Formato», con deshacer exacto; quien solo puede ver el libro no puede aplicarlo.
- **La galería.** Una muestra de cada estilo con sus colores exactos de Excel (decorativa) y su nombre en un texto
  legible aparte; se recorre con las flechas, Inicio y Fin. Los nombres están en español y en inglés.
- **En la hoja oscura.** El color de texto de un estilo sin relleno (por ejemplo «Título», azul oscuro) se aclara en
  pantalla, sin cambiar el tono, hasta que se lee sobre el fondo oscuro; al imprimir y en el archivo queda el color
  original.
- **Filas que crecen.** Un estilo o una fuente más grande que no cabe en la fila la agranda, como Excel (hasta 200
  filas por cambio; nunca la achica ni toca filas ocultas). Esas filas quedan con alto propio.
- **En XLSX** (`app/sheets/files/xlsx_cell_styles.py`). Cada estilo usado se guarda como estilo con nombre
  (`cellStyle` con su `builtinId`) y la celda lo usa, con todas sus partes escritas, como Excel. Al importar se
  reconoce por `builtinId` (aunque Excel guarde el nombre traducido o en otro orden) o por el nombre «Excel Built-in…»
  que deja LibreOffice; openpyxl cambia los números de estilos y de formatos al leer, así que los nombres y los
  formatos de los estilos se leen directamente de `styles.xml`. Si la celda tiene el mismo formato de número que su
  estilo, se toma el del catálogo (LibreOffice reescribe el de contabilidad). Los estilos propios del archivo llegan
  con su formato y un aviso, sin nombre; «Hipervínculo» y los de esquema se ignoran.
- **En ODS** (`app/sheets/files/odf_cell_styles.py`). Como LibreOffice al abrir un XLSX de Excel: un estilo común
  «Excel Built-in …» en `styles.xml` del que heredan las celdas; lo que la celda no tiene de las partes del estilo se
  escribe como «sin» (sin relleno, sin borde, color automático, 10 pt) para que se vea igual. Los bordes dobles van
  con sus anchos de línea, porque sin ellos LibreOffice los guarda en XLSX como finos.
- **Comprobado con LibreOffice** en los cuatro sentidos (XLSX→ODS, XLSX→XLSX, ODS→XLSX, ODS→ODS): el estilo, los
  colores (con una diferencia de 1–2 unidades en algunos tintes), los bordes y los formatos de número vuelven igual.

### 2.19 Hipervínculos (Fase 4)

Insertar → «Hipervínculo» (Ctrl+K, también en el menú de la celda), como el cuadro de Excel: una **página web**, un
**lugar de este libro** (una hoja y su celda o rango, o un nombre definido) o un **correo** con su asunto, más el texto
que muestra la celda y la información en pantalla. Las reglas están en `app/sheets/links.py` (servidor) y
`model/links.ts` (hoja); la operación es `link` (`app/sheets/ops.py`) y el cuadro, `LinkDialog.tsx`.

- **Dónde vive.** El vínculo es parte del formato de la celda (clave `lk`: `{u}` una dirección o `{l}` un lugar, con
  `t` la información en pantalla), así que viaja con la celda al ordenar, insertar, copiar, cortar, rellenar y
  deshacer. Insertar uno pone el aspecto de Excel (azul 0563C1 y subrayado); quitarlo lo quita (solo si sigue siendo
  ese azul o ese subrayado) y deja lo demás. «Borrar formatos» y «Borrar contenido» lo conservan, «Borrar todo» lo
  quita; pegar formatos y la brocha no lo llevan ni quitan el de destino (como Excel).
- **Solo direcciones seguras.** http, https, mailto, ftp y tel; `www.ejemplo.com` se vuelve `https://…` y
  `ana@ejemplo.com` un correo, como Excel. Archivos de la computadora, programas, rutas relativas y `javascript:` se
  rechazan en el servidor (también si llegan por otro camino, como un cambio de formato) y la hoja vuelve a revisar
  antes de abrir. Las páginas se abren en otra pestaña sin darles acceso a REQUIEM (`noopener noreferrer`).
- **El texto de la celda.** Con una celda (o la combinación activa) el cuadro cambia también el texto, que se guarda
  tal cual (nunca como fórmula); si la celda estaba vacía muestra la dirección, como Excel. Con varias celdas cada una
  conserva su texto, y una fórmula conserva su resultado. El servidor rechaza un texto para un rango.
- **Seguir el vínculo.** Al seleccionar la celda aparece una tarjeta debajo (como Hojas de cálculo de Google) con la
  dirección, la información en pantalla, «Modificar» y «Quitar»; Ctrl+clic en la celda (como Excel) y Alt+Intro (como
  Google) también lo siguen. Un lugar del libro selecciona su rango (también en otra hoja); si la hoja ya no existe,
  un aviso lo dice. Quien solo puede ver el libro sigue los vínculos pero no los cambia. Queda en el historial como
  «Hipervínculo», con deshacer exacto; con un filtro solo cambia las filas visibles.
- **En archivos.** XLSX: como Excel (`hyperlink` con su dirección, lugar e información en pantalla; el texto azul
  subrayado). ODS: `text:a` dentro del párrafo, como LibreOffice (los lugares como `#'Mi hoja'.B3`). XML de Excel 2003:
  `ss:HRef` y `ss:HRefScreenTip`. HTML: `<a href>` para páginas y correos (los lugares del libro quedan como texto).
  Al importar XLSX, ODS, XML de Excel 2003, `.xls` y páginas web llegan los vínculos seguros con su aspecto; los que
  llevan a archivos o programas se quedan como texto y el informe los cuenta.
- **Comprobado con LibreOffice** (XLSX→ODS, ODS→XLSX, XLSX→XLS): los vínculos web, de correo y a un lugar del libro
  vuelven igual.

### 2.20 Agrupar y subtotales (Fase 4, migración `0027_spreadsheet_outline`)

Datos → Agrupar, Desagrupar, Mostrar y Ocultar detalle, Borrar esquema, Configuración del esquema y Subtotales, como el
grupo «Esquema» de Excel. Las reglas están en `app/sheets/outline.py` y `app/sheets/subtotals.py` (servidor) y
`model/outline.ts` (hoja); el margen con los botones es `OutlineGutter.tsx` y los cuadros, `OutlineDialogs.tsx`.

- **Dónde vive.** Cada hoja guarda su esquema (`workbook_sheets.outline`, JSON): el nivel de cada fila y columna (0 a
  7, en tramos `[inicio, fin, nivel]`), qué grupos están contraídos y si los resúmenes van debajo y a la derecha. Un
  grupo de nivel N es una serie de filas seguidas con nivel N o más; su fila de resumen (la del botón) es la de debajo,
  o la de arriba si los resúmenes no van debajo. Insertar dentro de un grupo lo agranda y eliminar lo achica, como
  Excel; el esquema viaja al duplicar la hoja y deshacer lo deja exacto.
- **Agrupar y Desagrupar** (Alt+Shift+→ y Alt+Shift+←): con filas o columnas completas seleccionadas actúan sobre ellas;
  si no, preguntan si son las filas o las columnas de la selección. Más de 7 niveles se rechaza en el servidor.
- **El margen del esquema.** A la izquierda de los números de fila y sobre las letras de columna: una línea por grupo
  con su «−» (contraer) o «+» (expandir) en la fila de resumen y los botones de nivel (1, 2, 3…) que muestran el detalle
  hasta ese nivel. Respeta las filas y columnas inmovilizadas y el zoom; Ctrl+8 (Vista → Símbolos del esquema) lo
  oculta o lo muestra (solo en esta vista). Quien solo puede ver el libro ve el esquema pero no lo cambia.
- **Mostrar y Ocultar detalle.** Desde la celda activa: en una fila de resumen, el grupo que resume (primero el de más
  adentro); en una fila de detalle, el grupo más adentro que la contiene; si no hay de filas, el de columnas.
- **Subtotales.** Como el cuadro de Excel: «Para cada cambio en», «Usar función» (Suma, Cuenta, Promedio, Máx, Mín,
  Producto, Contar números, Desvest, Desvestp, Var y Varp), «Agregar subtotal a», «Reemplazar subtotales actuales»,
  «Salto de página entre grupos», «Resumen debajo de los datos» y «Quitar todos». Con una celda la lista es la región
  de datos que la rodea (la primera fila son los encabezados). El servidor inserta todas las filas de una vez (la
  operación `rows_many`, ver ARCHITECTURE.md), escribe `=SUBTOTALES(9,C2:C3)` (SUBTOTAL en inglés) con el rótulo en
  negrita («Total Norte», «Total general»; «Norte Total», «Grand Total» en inglés), el total general que no cuenta los
  subtotales de adentro y el esquema de 3 niveles. Sin reemplazar, agrega un nivel más adentro. «Quitar todos» quita
  las filas con SUBTOTAL de la lista, su esquema y sus saltos de página. No se pueden agregar dentro de una tabla
  (primero «Convertir en rango»). Hasta 1,000 grupos por vez.
- **En archivos.** XLSX: `outlineLevel` y `collapsed` en filas y columnas y `summaryBelow`/`summaryRight`, como Excel.
  ODS: `table:table-row-group` y `table:table-column-group` anidados (contraídos con `table:display="false"`), como
  LibreOffice. XLS (al importar): el nivel de cada fila y columna. Un esquema de más de 7 niveles no se importa y el
  informe lo dice. **Comprobado con LibreOffice** (XLSX→ODS, ODS→XLSX, XLSX→XLS): el esquema vuelve igual, y unos
  subtotales escritos por REQUIEM se abren en Excel como `=SUBTOTAL(9,C2:C3)` con sus niveles.

### 2.21 Evaluar fórmula y Ventana de inspección (Fase 4, migración `0028_spreadsheet_watches`)

Fórmulas → «Evaluar fórmula» y «Ventana de inspección», como el grupo «Auditoría de fórmulas» de Excel.

- **Evaluar fórmula.** El servidor arma los pasos (`app/sheets/calc/steps.py`, `GET
  /api/workbooks/{id}/sheets/{sheet}/evaluate?r&c`, permiso de lectura) con el mismo evaluador que calcula la
  celda: el analizador guarda dónde empieza y termina cada parte de la fórmula (`Spans`) y los pasos van en el orden de
  Excel, de adentro hacia afuera y de izquierda a derecha. Una referencia a una celda se vuelve su valor (una vacía
  muestra 0, como Excel); un rango de varias celdas se deja escrito; los argumentos que piden una referencia (FILA,
  DESREF, el rango de SUMAR.SI, BUSCARV…) no se reemplazan; SI, SI.ERROR, SI.ND y ELEGIR solo calculan la rama que
  toman, y SI.CONJUNTO y CAMBIAR, solo el primer argumento. Un paréntesis se reemplaza junto con su contenido. El
  cuadro (`EvaluateDialog.tsx`, `model/evaluate.ts`) subraya lo que se calculará, pone en cursiva el último valor,
  cuenta «Paso i de n» y, al final, «Reiniciar». **Paso a paso para entrar** abre la fórmula de la celda (o del
  nombre definido, la tabla u otra hoja) que está subrayada, una sola vez por celda, como Excel; **Paso a paso para
  salir** vuelve a la fórmula de afuera con su valor. Avisa si la fórmula usa ALEATORIO (los pasos pueden no coincidir
  con la celda), si no se puede leer (#ERROR!) o si tiene más de 500 pasos (muestra los primeros y el resultado). Con
  coma decimal escribe los números como la hoja. Quien solo puede ver el libro también puede usarlo.
- **Ventana de inspección.** Un panel que no tapa la hoja (`WatchPanel.tsx`, `model/watches.ts`) con las celdas
  inspeccionadas de todo el libro: Hoja, Nombre (el nombre definido que apunta solo a esa celda; primero los del
  libro), Celda, Valor y Fórmula, leídos del servidor en cada revisión (`GET /api/workbooks/{id}/watches`). Cada
  hoja guarda sus celdas (`workbook_sheets.watches`, hasta 500) con la operación `watches`, así que agregar y eliminar
  quedan en el historial («Inspección») y se deshacen; las celdas siguen a las filas y columnas que se insertan o
  eliminan (y desaparecen si se elimina su fila), viajan al duplicar la hoja y quien solo puede ver el libro ve el panel
  pero no lo cambia. «Ir a» lleva a la celda en su hoja.
- **En archivos.** XLSX: `<cellWatches><cellWatch r="B3"/>` de cada hoja, como Excel (al importar y al descargar).
  ODS no tiene inspecciones (LibreOffice tampoco).

### 2.22 Objetos de dibujo (Fase 4, migración `0029_spreadsheet_drawings`)

Insertar → Imagen, Formas, Íconos y Cuadro de texto; Inicio → Seleccionar objetos; Diseño de página → Organizar
(Alinear, Agrupar, Desagrupar y Panel de selección), y el menú contextual «Formato de forma», que aparece al final de
la barra mientras hay objetos seleccionados, como en Excel.

- **Modelo (servidor).** Cada hoja guarda sus objetos en `workbook_sheets.meta.objects`, en orden de dibujo (el primero
  queda al fondo), hasta 500 por hoja (`app/sheets/drawings.py`). Cada objeto está anclado a una celda (fila, columna
  y desplazamiento en píxeles, como el ancla de una celda de Excel) y tiene ancho, alto, giro, volteo horizontal y
  vertical, nombre, texto alternativo, oculto y grupo. Tipos: imagen (con borde opcional), forma (31 formas de Excel:
  líneas y flechas, rectángulos, óvalo, triángulos, rombo, flechas de bloque, estrellas, llamadas…) con relleno,
  línea, grosor y texto con su fuente y alineación, cuadro de texto y gráfico (72 íconos). Tres operaciones con
  deshacer exacto: `objects_put` (agrega o reemplaza por id), `objects_delete` y `objects_order` (el orden completo);
  los objetos se mueven con las filas y columnas que se insertan o eliminan y viajan al duplicar la hoja o el libro.
- **Imágenes.** `POST /api/workbooks/{id}/images` (permiso de edición): PNG, JPEG, GIF, WebP o BMP de hasta 5 MB y
  40 millones de píxeles, revisadas con Pillow y guardadas de nuevo sin metadatos (lado máximo 4096 px), una sola vez
  por libro aunque se usen varias veces; hasta 300 imágenes y 60 MB por libro. `GET …/images/{img}` las sirve a quien
  puede ver el libro, con caché inmutable. Un ícono se guarda como PNG del color elegido (se dibuja en el navegador
  desde el ícono vectorial), así se ve igual en Excel.
- **En la hoja** (`DrawingLayer.tsx`, `useDrawings.ts`, `DrawingPanels.tsx`, `model/drawings.ts`). Los objetos se
  dibujan sobre las celdas con el zoom y los paneles inmovilizados. Una forma se dibuja arrastrando (Mayús la deja
  cuadrada o la línea a 45°) o con un clic que la pone de tamaño normal; al escribir con una forma seleccionada se
  escribe en ella (F2 o doble clic para modificar). Clic selecciona, Ctrl o Mayús + clic agrega o quita, y «Seleccionar
  objetos» selecciona con un marco. Se mueven arrastrando o con las flechas (Mayús, de 10 en 10 px), se cambian de
  tamaño con sus 8 controladores (en una esquina, Mayús conserva la proporción; en una imagen o un ícono la
  conserva sin Mayús) y se giran con su
  controlador (Mayús, de 15 en 15°) o Alt+←/→. Tab pasa al siguiente objeto, Ctrl+A los selecciona todos, Supr los
  elimina, Ctrl+D duplica y Ctrl+G / Ctrl+Mayús+G agrupan y desagrupan; un grupo se mueve como uno. Cada cambio se
  envía cuando termina el gesto (las flechas, al dejar de pulsarlas) y se puede deshacer. En el teléfono los
  controladores son más grandes y un toque selecciona.
- **Formato** (panel que no tapa la hoja): relleno o sin relleno, línea y grosor, color del ícono, texto con tamaño,
  color, negrita, cursiva, subrayado y alineación; ancho y alto (con bloqueo de proporción), giro, voltear, nombre y
  texto alternativo; ordenar (traer al frente, traer adelante, enviar atrás, enviar al fondo), las 8 alineaciones de
  Excel (izquierda, centro, derecha, arriba, medio, abajo, distribuir horizontal y vertical, que pide tres objetos) y
  agrupar.
- **Panel de selección**: la lista de los objetos de la hoja, del frente al fondo, para seleccionarlos (Ctrl o Mayús
  para varios), cambiarles el nombre (doble clic o F2), ocultarlos o mostrarlos (uno o todos) y cambiar su orden.
- **Accesibilidad.** La capa de objetos no es parte de la cuadrícula para los lectores de pantalla (la cuadrícula solo
  puede tener filas); el foco se queda en la hoja, el teclado maneja los objetos y el texto anunciado dice cuántos hay
  seleccionados y cuál. El panel de selección y el de formato se manejan con teclado y pasan la revisión de axe.
- **En archivos.** XLSX: imágenes, formas con texto, cuadros de texto, líneas y flechas y grupos, en orden, con giro,
  volteo, colores, bordes, texto alternativo y ocultos, como un dibujo de Excel (`xl/drawings`). Al importar se leen
  las tres clases de ancla de Excel, los colores del tema y de estilo y los grupos anidados; lo que no se importa
  (escalas de tiempo, imágenes vinculadas a otro sitio, entrada de lápiz, formas libres, formas sin equivalente) queda en
  el informe. ODS: imágenes y gráficos (como imagen) anclados en su celda, al importar y al descargar; las formas de un
  ODS quedan en el informe. **Comprobado con LibreOffice**: abre el XLSX y el ODS con sus objetos y su ODS vuelve a
  REQUIEM con las imágenes.

### 2.23 Gráficos (Fase 4)

Insertar → Gráfico y el menú contextual «Diseño de gráfico» (Cambiar tipo de gráfico, Seleccionar datos, Cambiar entre
filas y columnas, Agregar elemento de gráfico, Cambiar colores y Guardar como imagen), que aparece al final de la barra
mientras hay un gráfico seleccionado, como en Excel.

- **Modelo (servidor, `app/sheets/charts.py`).** Un gráfico es un objeto de dibujo (`kind: "chart"`, ver 2.22): se
  ancla, se mueve, cambia de tamaño, se ordena, se agrupa y se deshace igual que una forma (no se gira ni se voltea,
  como en Excel). Tipos: columnas, barras, líneas y áreas (agrupadas, apiladas y 100 % apiladas), circular, anillo,
  dispersión (solo marcadores, con líneas rectas o suavizadas), burbujas, radial, histograma, Pareto, cascada,
  embudo y combinados (columnas, líneas y áreas, con eje secundario). Cada serie guarda sus rangos como fórmulas con
  la hoja, como Excel (`='Hoja 1'!$B$2:$B$6`), con nombre escrito o tomado de una celda, color, grosor, marcadores,
  suavizado, etiquetas, oculta y línea de tendencia. Los rangos siguen a la hoja: filas y columnas insertadas o
  eliminadas (una fila insertada dentro de los datos agranda la serie), hojas renombradas o eliminadas (`#REF!`),
  cortar y pegar, y al duplicar la hoja la copia muestra sus propios datos; todo con deshacer exacto. Circular,
  histograma, Pareto, cascada y embudo dibujan la primera serie y conservan las demás, como Excel.
- **Datos (servidor, `app/sheets/chart_data.py`).** `GET /api/workbooks/{id}/sheets/{sheet}/charts` lee los valores
  de las celdas con su formato (filas y columnas ocultas fuera, salvo «Mostrar datos en filas y columnas ocultas»;
  texto como 0; vacías como espacio, cero o línea continua, como Excel) y calcula lo que Excel calcula: intervalos del
  histograma (regla de Scott redondeada a tres cifras, ancho o número de intervalos, desbordamiento y
  subdesbordamiento), el orden y el acumulado del Pareto, las barras de la cascada con sus totales y las líneas de
  tendencia (lineal, exponencial, logarítmica, polinómica de orden 2 a 6, potencial y media móvil) con su ecuación,
  R² y pronóstico hacia adelante y atrás. `POST …/charts/preview` calcula un gráfico que todavía no se guarda (los
  cuadros lo usan para la vista previa). Hay un límite de celdas leídas por petición; si se alcanza, se dibujan las
  primeras y la hoja lo avisa. Nadie de otra organización puede leerlos.
- **En la hoja** (`ChartView.tsx`, `chartPlots.tsx`, `useChartData.ts`, `model/charts.ts`). Se dibujan en SVG con
  los colores del tema de Office y las medidas de Excel (separación y superposición de las barras, ejes con pasos
  «redondos» que empiezan en cero, etiquetas, leyenda en cualquier lado, título automático con el nombre de la serie).
  Los valores llegan del servidor cada vez que cambia el libro, así que el gráfico cambia al escribir en sus celdas.
  Cada punto dice su serie, categoría y valor al pasar el puntero. Doble clic abre el panel Formato.
- **Insertar.** Desde una celda toma el bloque de datos (o la selección), adivina encabezados y categorías y propone
  los gráficos recomendados en el orden de Excel; «Todos los gráficos» muestra las 11 familias y sus 28 variantes
  con vista previa calculada por el servidor. Superficie y Mapa aparecen como «Próximamente». **Seleccionar datos**:
  el rango del gráfico, cada serie (nombre, valores, categorías o X, tamaños), agregar, quitar y ordenar series,
  cambiar entre filas y columnas, celdas vacías y datos ocultos, con vista previa. **Cambiar tipo** conserva las
  series y su formato.
- **Formato** (panel de 2.22): elementos (título, leyenda, etiquetas de datos, títulos de ejes, líneas de cuadrícula),
  estilos de color (10 paletas de Office), fondo, área de trazado, borde y color del texto; cada serie (color, grosor,
  marcadores, suavizado, etiquetas, tipo y eje secundario en los combinados, ocultar, línea de tendencia con ecuación,
  R² y nombre); ejes (mínimo, máximo, unidad mayor, escala logarítmica, orden inverso y formato de número); separación,
  superposición, agujero del anillo, intervalos del histograma y totales de la cascada.
- **Guardar como imagen** descarga un PNG del gráfico con su nombre (también para quien solo puede ver).
- **Accesibilidad.** El cuadro de insertar y el de seleccionar datos se manejan con teclado y pasan la revisión de axe.
  Como los demás objetos (2.22), el gráfico se selecciona y se mueve con el teclado y se anuncia por su nombre; el
  texto alternativo del panel Formato se guarda con él.
- **En archivos (XLSX).** Al descargar, cada gráfico es un gráfico de Excel (`xl/charts/chartN.xml`,
  `app/sheets/files/xlsx_charts.py`) con sus rangos, así que en Excel y en LibreOffice sigue a las celdas: tipo,
  agrupación, combinados con eje secundario, series (nombre desde su celda, color, grosor, marcadores, suavizado,
  etiquetas, oculta), líneas de tendencia con ecuación y R², ejes (mínimo, máximo, unidad, logarítmica, orden inverso,
  formato, cuadrícula, título), leyenda, título (el automático de una serie queda unido a su celda), fondo, borde,
  área de trazado, color del texto, celdas vacías y datos ocultos, con los valores en caché para los visores que no
  calculan. Histograma, Pareto, cascada y embudo son gráficos de Office 2016 que LibreOffice no dibuja: se guardan como
  el gráfico clásico que se ve igual (columnas; columnas con la línea del acumulado en el eje secundario; columnas
  apiladas con una base invisible; barras apiladas centradas) con los valores ya calculados, y con una extensión que
  guarda el gráfico de REQUIEM: al importar en REQUIEM vuelven a ser el gráfico original, con sus rangos. Al importar
  (`xlsx_chart_read.py`) se leen los gráficos de Excel y de LibreOffice (columnas, barras, líneas, áreas, circular,
  anillo, dispersión, burbujas, radial y combinados, con todo lo anterior y los colores del tema) y los de Office 2016
  (histograma con sus intervalos, Pareto, cascada con sus totales y embudo); los rangos quedan como en REQUIEM y sus
  valores se leen de las celdas. Lo que no tiene equivalente queda en el informe: cotizaciones, superficie, mapas,
  rectángulos, proyección solar y cajas y bigotes no se importan; los 3D quedan en 2D, «circular con subgráfico»
  queda circular, y las series con los valores escritos en el gráfico (sin celdas) se omiten. **Comprobado con
  LibreOffice**: abre nuestros gráficos y REQUIEM importa los que LibreOffice guarda en XLSX. ODS: todavía no viajan
  (ver 6).

### 2.24 Tablas dinámicas (Fase 4, migración `0030_spreadsheet_pivots`)

✅ En la hoja y en XLSX: el servidor y la interfaz (Insertar → Tabla dinámica, la lista de campos, los botones de la
hoja y los menús «Analizar tabla dinámica» y «Diseño de tabla dinámica») están listos y probados, y las tablas
dinámicas viajan en XLSX en los dos sentidos. Los gráficos dinámicos ✅ también (en la hoja y en XLSX). Las
segmentaciones ✅ también (en la hoja y en XLSX). En ODS todavía se importan solo sus valores (con aviso).

- **Modelo (`app/sheets/pivots.py`, columna `workbook_sheets.pivots`).** Cada tabla dinámica vive en la hoja donde
  está su resultado: nombre («TablaDinámica1»), origen (un rango con su hoja, `=Ventas!$A$1:$D$200`, una columna
  completa o una tabla del libro, `=Ventas2026`), la celda de arriba a la izquierda y las cuatro áreas de Excel:
  filtros, columnas, filas y valores. «Σ Valores» va en filas o columnas (en columnas si no se dice, como Excel) cuando
  hay dos o más campos de valores. Cada campo de valores tiene su función (suma, cuenta, promedio, máximo, mínimo,
  producto, contar números, desviación estándar y varianza, de muestra y de población), «Mostrar valores como» (% del
  total general, de la columna, de la fila, del total de la fila o columna principal, total acumulado en número o en
  porcentaje, clasificación de menor a mayor y de mayor a menor, con su campo base), nombre propio y formato de número.
  Cada campo de filas, columnas o filtros tiene sus elementos ocultos, su orden (por etiqueta o por un valor, de menor
  a mayor o al revés), sus subtotales, sus elementos contraídos y su agrupación: fechas por años, trimestres, meses y
  días (uno o varios niveles; cada nivel es un campo, como «Años» en Excel) y números en intervalos (desde, hasta y
  cada cuánto). Diseño: compacto, esquema o tabular; totales generales de filas y columnas; subtotales arriba o abajo;
  encabezados de campo; texto para celdas vacías; estilo (Claro 16, el de Excel al crearla, Medio 9 o ninguno) y
  autoajustar anchos. Hasta 50 por hoja.
- **Cálculo (`app/sheets/pivot_engine.py`, sin base de datos).** Como Excel: los títulos del origen son los campos
  (ninguno vacío; los repetidos llevan un número), cada fila un registro (también las ocultas), los elementos no
  distinguen mayúsculas, las celdas vacías son «(en blanco)» y van al final, el orden es números, textos, valores
  lógicos y errores, y los elementos ocultos no cuentan en ningún total. Los totales se calculan una vez por
  combinación (de lo más detallado a los totales, con la varianza de Welford para no perder precisión). Una celda sin
  ningún valor queda vacía (o con el texto de «celdas vacías»); los errores del origen pasan al resumen y la cuenta los
  cuenta; el promedio sin números da `#¡DIV/0!`. El resultado se escribe en las celdas, como en Excel, en el idioma
  del libro («Etiquetas de fila», «Total general», «Suma de Ventas», «Trim.1», «ene»…), con sangría por nivel, los
  números y fechas de las etiquetas con su formato, el formato de número de la columna de origen en los valores (Excel
  usa General; aquí se conserva la moneda o el número de la columna) y «0.00%» en los porcentajes. El servidor deja
  también dónde van los botones (contraer y expandir, filtro de cada área y el lugar de una tabla vacía) y el ancho de
  cada columna. Límites: 100 000 registros, 200 000 celdas del origen, 1000 campos y 50 000 celdas de resultado.
- **Operaciones (`ops.py`).** `pivot_put` crea o cambia una tabla dinámica (campos, diseño, origen o lugar: también
  «Mover tabla dinámica») y la calcula con los datos de ahora; si en el destino hay datos, responde
  `sheet.pivot_not_empty` con el rango para preguntar antes de reemplazarlos, como Excel. `pivot_refresh` es
  «Actualizar» (una o varias de una hoja) y «Actualizar todo» (todas las del libro); al actualizar, los campos que ya
  no están en el origen se quitan de la tabla dinámica. `pivot_delete` la elimina con sus celdas. Todo con deshacer
  exacto (las celdas, los anchos y la definición). Sus celdas no se escriben a mano, no se pegan, no se ordenan ni se
  combinan, y una tabla no puede encimarse con ella (`sheet.pivot_cells`, `sheet.pivot_merge`, `sheet.table_pivot`);
  darles formato sí se puede. Borrar el contenido de toda la tabla dinámica la elimina, como en Excel. No puede
  encimarse con su origen, con otra tabla dinámica, con una tabla ni con celdas combinadas.
- **Sigue a la hoja.** Se mueve con las filas y columnas que se insertan o eliminan antes de ella (y se va si se
  eliminan todas las suyas); insertar o eliminar solo una parte se rechaza (`sheet.pivot_split`), como en Excel. Su
  origen sigue a sus celdas como las fórmulas (filas insertadas en los datos lo agrandan), a la hoja renombrada, al
  bloque cortado y pegado, y queda en `#REF!` si se elimina la hoja (actualizar lo avisa). Con una tabla de origen,
  crece con la tabla, sigue su nombre nuevo y, si la tabla se convierte en rango, el origen pasa a ser ese rango. Al
  duplicar la hoja, la copia lleva sus tablas dinámicas con el mismo origen.
- **API.** `POST /api/workbooks/{id}/pivots/source` revisa un origen y devuelve sus campos (título y si es de números,
  fechas o texto) y cuántos registros tiene; `GET /api/workbooks/{id}/sheets/{sheet}/pivots/{pivot}/items?field=…`
  lista los elementos de un campo para su filtro (también los ocultos, con su etiqueta). Solo leen y nadie de otra
  organización puede usarlos.
- **Interfaz (`PivotDialogs.tsx`, `PivotPane.tsx`, `usePivots.tsx`, `model/pivots.ts`).**
  - **Crear.** Insertar → Tabla dinámica (o «Resumir con tabla dinámica» dentro de una tabla) abre «Crear tabla
    dinámica»:
    - el origen es el bloque de datos de la celda activa, el rango seleccionado o la tabla;
    - el destino es una hoja nueva (en A3, como Excel) o una celda de una hoja existente;
    - el servidor revisa el origen antes de crear la tabla;
    - si en el destino hay datos, el cuadro pregunta «¿Desea reemplazar…?» con el rango.
  - **Una sola operación.** La hoja nueva y la tabla dinámica van en un solo lote (`pivot_put` con `sheet: "new"`), y
    Ctrl+Z quita las dos.
  - **Lista de campos.** Es un panel que no bloquea la hoja: aparece al estar dentro de una tabla dinámica (en el
    teléfono, al crearla o desde el menú). Tiene buscar campos y una casilla por campo: los números van a Valores con
    Suma y lo demás a Filas, como Excel. Las cuatro áreas muestran sus campos con botones para subir, bajar, mover a
    otra área, configurar y quitar. En la computadora también se arrastran.
  - **Configuración.** «Configuración de campo de valor» elige la función, «Mostrar valores como» con su campo base,
    el nombre y el formato de número. «Configuración de campo» tiene subtotales, orden (por etiqueta o por un valor) y
    agrupar (fechas por partes o números en intervalos, con su validación). «Opciones» cambia el nombre, el texto de
    las celdas vacías, autoajustar y los encabezados.
  - **En la hoja.** Un recuadro marca la tabla vacía. Cada elemento con detalle tiene un botón «−»/«+» para contraerlo
    o expandirlo. Los encabezados («Etiquetas de fila» y «de columna») y los campos de Filtros tienen un botón de
    filtro: elige el campo si hay varios, ordena, busca y marca los elementos. Alt+↓ lo abre desde el teclado.
  - **Menús contextuales.** Aparecen con la celda activa dentro de una tabla dinámica.
    - «Analizar tabla dinámica»: nombre, opciones, configuración de campo, expandir y contraer el campo, actualizar,
      actualizar todo, cambiar el origen, borrar campos, mover (también a otra hoja), eliminar (con confirmación),
      lista de campos y encabezados.
    - «Diseño de tabla dinámica»: subtotales, totales generales («solo filas» es la columna de la derecha, como
      Excel), forma compacta, de esquema o tabular, y estilo. Cada opción es una casilla con su estado.
  - **Permisos.** Quien solo puede ver abre la lista de campos sin poder cambiarla; el servidor también lo revisa.
- **En XLSX (`app/sheets/files/xlsx_pivots.py`).**
  - **Exportar.** Cada tabla dinámica va con su propia caché (`pivotCacheDefinition` con el origen —un rango con su
    hoja o el nombre de una tabla— y los elementos de cada campo, y `pivotCacheRecords` con los registros) y su
    definición `pivotTable`: áreas, elementos ocultos y contraídos, orden (también por un campo de valores),
    subtotales arriba o abajo, fechas agrupadas (con los campos «Años», «Trimestres»… que agrega Excel), números en
    intervalos, forma compacta, de esquema o tabular, totales generales, encabezados, texto de las celdas vacías,
    campos de valores (función, «Mostrar valores como» —las opciones de Excel 2010 van en su extensión x14—, nombre y
    formato), filtros (un elemento elegido o varios) y estilo. Va marcada para actualizarse al abrir
    (`refreshOnLoad`); las celdas que calculó REQUIEM ya están en la hoja, así que se ve igual antes de actualizar.
  - **Importar.** Se lee la definición y su caché y el servicio la vuelve a calcular con los datos del libro
    (`Applier.adopt_pivots`, en su lugar, con su nombre; si se repite, recibe otro). Su origen sigue a las hojas y
    tablas que se renombran al importar. Lo que REQUIEM todavía no reproduce (orígenes externos, OLAP o de
    consolidación, campos y elementos calculados, subtotales personalizados, agrupación manual o por horas, filtros
    de etiqueta o de valor, «Diferencia de», «% de»), o una que no cabe o está dañada, queda con los valores del
    archivo como celdas normales, con el aviso `pivots`. Un orden manual de elementos que no es de la A a la Z ni de
    la Z a la A se ordena de la A a la Z, con el aviso `pivots_order`. Al importar en la celda seleccionada se traen
    sus valores (aviso `pivots_here`). openpyxl ya no lee las tablas dinámicas (se le quitan sus vínculos antes de
    abrir el libro), así que una que no entiende no impide importar el archivo.
  - **Comprobado con LibreOffice** (no hay Excel en las pruebas): LibreOffice abre la tabla dinámica que escribe
    REQUIEM, la calcula con su motor y da los mismos números; REQUIEM lee la que guarda LibreOffice (que no guarda
    en XLSX qué elementos están contraídos). Excel la actualiza al abrir por `refreshOnLoad`.
  - **ODS.** Los pilotos de datos de ODS todavía no se importan: quedan sus valores, con el aviso `pivots_ods`. Al
    exportar a ODS se escriben sus valores.
- **Gráficos dinámicos (`app/sheets/pivot_charts.py`).** ✅ En la hoja y en XLSX.
  - **Interfaz.** Insertar → Gráfico dinámico, como Excel: con la celda activa en una tabla dinámica abre «Insertar
    gráfico dinámico» (solo los tipos que admite, con vista previa de sus datos) y el gráfico queda a su derecha;
    sobre datos abre «Crear gráfico dinámico» (el mismo cuadro de origen y lugar que la tabla dinámica) y crea la
    tabla dinámica y su gráfico en un solo cambio (una hoja nueva incluida: `objects_put` con `sheet` «new»), vacío
    hasta que la tabla dinámica tiene valores (lo dice en el centro). «Analizar tabla dinámica» → Gráfico dinámico
    hace lo mismo. En «Diseño de gráfico», «Cambiar entre filas y columnas» cambia los campos de filas de la tabla
    dinámica por los de columnas (como Excel) y «Seleccionar datos» dice que sus datos se cambian en la lista de
    campos; «Cambiar tipo de gráfico» ofrece solo los tipos que admite. Un subtipo con marcadores o la combinación
    con líneas se guardan en cada lugar de serie (`newPivotChart`). El formato, el título, la leyenda, Guardar como
    imagen, mover, copiar y el panel de selección son los de cualquier gráfico.
  - **Modelo.** Un gráfico (2.23) con `pivot` (el identificador de una tabla dinámica del libro) dibuja lo que ella
    muestra: una categoría por cada fila de elementos (sin subtotales ni totales generales; un elemento contraído es
    una sola categoría) y una serie por cada columna de elementos, con los nombres unidos como en Excel («A - Suma de
    Ventas»). Lo calcula el motor junto con la tabla dinámica (`pivot_engine.chart_layout`, guardado en `chart`).
    Tipos: columnas, barras, líneas, áreas, circular, anillo y radial (los que Excel permite). Puede no tener series
    (una tabla dinámica sin valores).
  - **Sigue a su tabla dinámica.** Cada vez que la tabla dinámica se calcula (crear, cambiar campos, filtrar,
    contraer, actualizar, importar) el servidor vuelve a armar las series (`bind`): sus rangos apuntan a las celdas
    de la tabla dinámica, así que se mueven con ella al insertar filas, y el formato de cada serie (color, tipo,
    eje, etiquetas, tendencia) se conserva por su lugar. Los datos (`chart_data.py`) dejan fuera las filas de
    subtotales y usan las etiquetas de todos los niveles («Norte - A»). Deshacer es exacto. Eliminar la tabla
    dinámica (o borrar todo su contenido) elimina sus gráficos; duplicar la hoja da a la copia su propia tabla
    dinámica y su gráfico es de ella. Un gráfico de una tabla dinámica que no existe se rechaza
    (`sheet.chart_pivot`).
  - **En XLSX.** Como Excel, cada gráfico guarda de qué tabla dinámica es (`<c:pivotSource>` con
    «[Libro.xlsx]Hoja!TablaDinámica1»). Al importar, después de calcular las tablas dinámicas, cada gráfico se une
    a la suya por la hoja y el nombre (también si la hoja se renombró al importarla); si su tabla dinámica no se
    pudo traer, queda como un gráfico normal con lo que dibujaba, y si no dibujaba nada no se trae (aviso
    `pivot_charts`). LibreOffice abre el gráfico, pero como gráfico normal (no lee `pivotSource` en XLSX), y así
    vuelve a REQUIEM.
  - **Diferencias con Excel.** No hay botones de campo dentro del gráfico; el formato de una serie se conserva por su
    lugar, no por su elemento; las categorías de varios niveles se unen en un solo eje («Norte - A»).
- **Segmentaciones de datos (`app/sheets/slicers.py`; `SlicerView.tsx`, `SlicerDialogs.tsx`, `useSlicers.tsx`,
  `model/slicers.ts`, `files/xlsx_slicers.py`).** ✅ En la hoja y en XLSX: el servidor, la interfaz y los archivos están
  listos y probados.
  - **Interfaz.** Insertar, Datos, Diseño de tabla y Analizar tabla dinámica → «Segmentaciones» con la celda activa
    en una tabla dinámica o en una tabla (si no, lo dice): el cuadro «Insertar segmentación de datos» con una casilla
    por campo pone una segmentación por campo a la derecha de su destino, en cascada, con el nombre del campo
    («Producto», «Producto 1»…). Se dibuja sobre la hoja con los colores de su estilo (al 100 % y escalada con el
    zoom): un clic en un botón elige solo ese elemento; Ctrl + clic (o el botón «Selección múltiple» del encabezado)
    agrega o quita; elegirlos todos, o quitar el último, quita el filtro; «Borrar filtro» del encabezado; los
    elementos sin datos con los demás filtros, atenuados y al final; el encabezado sirve para moverla y los
    controladores para cambiar su tamaño. Con una segmentación elegida aparece la pestaña «Segmentación»:
    «Configuración de segmentación…» (nombre, título, encabezado, orden, columnas de botones y los 12 estilos),
    «Elementos de la segmentación…» (la lista con casillas, para el teclado y los lectores de pantalla: la capa de
    objetos está oculta para ellos), «Borrar filtro», texto alternativo, formato (tamaño y posición), organizar,
    alinear, agrupar, duplicar y eliminar. Si elegir haría crecer la tabla dinámica sobre celdas con datos, pide
    confirmación. Quien solo puede ver el libro ve las segmentaciones pero no filtra con ellas.
  - **Modelo.** Un objeto de dibujo (`drawings.SlicerObj`, tipo «slicer») de un campo de una tabla dinámica
    (`pivot`, su identificador) o de una columna de una tabla (`table`, su nombre: es único en el libro), con título,
    encabezado, columnas de botones (1 a 20), orden (A→Z o Z→A) y uno de los 12 estilos de Excel
    («SlicerStyleLight1»…«SlicerStyleDark6»). Puede estar en otra hoja que su destino.
  - **Lo elegido se guarda donde Excel lo aplica**, no en el objeto: en una tabla dinámica, los elementos ocultos de
    ese campo (el mismo filtro que su botón; si el campo no está en ninguna área, filtra igual mientras tenga su
    segmentación, como Excel: `pivot_engine.Pivot(slicers=…)`); en una tabla, el criterio de esa columna en su filtro
    («Filtrar por valores»; la tabla necesita sus botones de filtro, `sheet.table_no_filter`).
  - **Botones** (`GET /api/workbooks/{id}/sheets/{hoja}/slicers`): cada elemento del campo (de la A a la Z o al
    revés; «(en blanco)» al final, con la etiqueta como se escribió primero), si está elegido y si tiene datos con
    los filtros de los **otros** campos (Excel atenúa los que no tienen); `filtered` si alguno está sin elegir y
    `missing` («target» o «field») si su destino o su campo ya no están.
  - **Elegir** (operación `slicer_select`, con deshacer exacto): `keys` son los elementos que se ven (None =
    «Borrar filtro»); elegir todos quita el criterio; no se puede dejar ninguno (`sheet.slicer_empty`). La tabla
    dinámica se vuelve a calcular (si crece encima de otros datos pide confirmación, `overwrite`). Errores:
    `sheet.slicer_missing`, `sheet.slicer_target`, `sheet.slicer_field`.
  - **Sigue a su destino.** Eliminar la tabla dinámica (o borrar todo su contenido) elimina sus segmentaciones;
    convertir la tabla en rango también (como Excel); renombrar la tabla o una de sus columnas las actualiza;
    duplicar la hoja da a la copia segmentaciones de su propia tabla dinámica o tabla. Quitar la segmentación de un
    campo que no está en ninguna área deja de filtrar (se borra lo oculto; si la tabla dinámica crecería encima de
    otros datos, se pide borrar antes el filtro: `sheet.slicer_release`); agregar una segmentación a un campo que
    tenía algo oculto lo vuelve a aplicar.
  - **En XLSX** (`files/xlsx_slicers.py`). Al descargar, cada segmentación va como la guarda Excel: su caché
    (`xl/slicerCaches`, con el nombre definido `Slicer_…` = #N/A que agrega Excel), la parte `xl/slicers` de su hoja
    (nombre, título, encabezado, columnas y estilo) y su marco en el dibujo (`sle:slicer` dentro de
    `mc:AlternateContent`, con un rectángulo de respaldo que explica qué es para los programas sin segmentaciones).
    La de una tabla dinámica (Excel 2010) lleva los elementos del campo con los elegidos y los que no tienen datos;
    la tabla dinámica lleva el número de su caché para segmentaciones y los elementos ocultos del campo, también si
    el campo no está en ninguna área. La de una tabla (Excel 2013) dice la tabla y la columna; lo elegido es el filtro
    de la tabla, que ya viaja. El nombre de una segmentación es único en el libro (como en Excel): si se repite, se
    numera («Región 1»). openpyxl no tiene segmentaciones: sus partes se agregan al paquete ya escrito. Al importar,
    el marco del dibujo se completa con su parte y su caché; la tabla dinámica (que conserva su identificador desde
    el archivo) se calcula ya con sus segmentaciones, y lo elegido en un campo sin área se toma de la caché si la
    tabla dinámica no lo trae. No se importan (y se informa) las de una tabla dinámica o tabla que no se pudo traer,
    las OLAP y las escalas de tiempo; los nombres `Slicer_…` no se importan como nombres de la persona; al importar
    hojas a un libro abierto, la segmentación sigue a su tabla renombrada. **Comprobado:** ida y vuelta en REQUIEM
    con todo lo anterior, openpyxl abre el archivo y LibreOffice lo abre (muestra los rectángulos de respaldo y
    conserva la tabla dinámica). **No comprobado en Excel** (no está disponible aquí): el formato sigue la
    especificación de Excel 2010 y 2013 (MS-XLSX). ODS no tiene segmentaciones: no se escriben.
  - **Diferencias con Excel.** Una segmentación filtra una sola tabla dinámica o tabla (sin «Conexiones de
    informe»); un campo agrupado por fechas en la tabla dinámica no tiene segmentación (`sheet.slicer_grouped`) y la
    de un campo agrupado en intervalos no se escribe en XLSX; en una tabla, la columna se reconoce por su nombre.
- **Diferencias con Excel.**
  - Los valores usan el formato de número de su columna de origen, en vez de General.
  - Los campos de Filtros no se agrupan.
  - El formato puesto a mano en las celdas de la tabla se pierde al recalcularla.
  - No hay orden por listas personalizadas ni «Aplazar actualización del diseño».
  - No se contrae elemento por elemento con el teclado (sirven «Expandir/Contraer el campo» del menú y los botones
    de la hoja).
  - Al actualizar, los campos que ya no están en el origen se quitan y se avisa en un mensaje.

### 2.25 Ir a especial y selección de varias áreas (Fase 4)

✅ En la hoja: Inicio → Buscar y seleccionar → **Ir a especial** (el cuadro de Excel) y sus atajos **Seleccionar
fórmulas**, **Seleccionar constantes**, **Seleccionar celdas con formato condicional** y **Seleccionar celdas con
validación**. Lo encontrado queda como una **selección de varias áreas**, que también se arma con **Ctrl+clic** y
Ctrl+arrastrar (en celdas y en los encabezados de filas y columnas).

- **Servidor** (`app/sheets/special.py`, `POST /api/workbooks/{id}/sheets/{sid}/special`, permiso `data.read`): busca
  constantes y fórmulas por tipo de valor, celdas en blanco, región actual, diferencias entre filas y columnas,
  precedentes y dependientes (directos o de todos los niveles, en la misma hoja), última celda, solo celdas visibles y
  celdas con formato condicional o validación (todas o las de las reglas de la celda activa). Con una sola celda
  elegida busca en la hoja; con un rango o varias áreas, solo dentro. Junta las celdas en rectángulos; con más de
  2,000 áreas responde que la selección es demasiado grande (no entrega una parte).
- **Objetos** elige todos los objetos de dibujo visibles de la hoja (en la página, sin el servidor).
- **El cuadro** (`GoToSpecialDialog.tsx`, `model/special.ts`): dos columnas de opciones (una en el teléfono); los
  tipos de valor van con Constantes y Fórmulas, los niveles con Precedentes y Dependientes y «Todos / Iguales a la
  celda activa» con Formatos condicionales y Validación. Sin nada que elegir dice «No se encontraron celdas.» y sigue
  abierto, como Excel. Al elegir, avisa cuántas celdas y áreas quedaron.
- **La selección** (`model/areas.ts`): el área actual es la última; la celda activa sigue si quedó dentro de lo
  encontrado. Cada área se dibuja sombreada con borde punteado y los encabezados de sus filas y columnas se marcan.
  **Enter** y **Mayús+Enter** recorren las celdas de un área y pasan a la siguiente; **Tab** recorre por filas. Un clic
  normal o una flecha vuelven a una sola celda; Mayús+clic y Mayús+flecha cambian solo el área actual. El cuadro de
  nombre muestra la celda activa.
- **Lo que hace con todas las áreas** (en un solo cambio, con un solo deshacer): **Suprimir** y Borrar (todo,
  contenido, formatos); **Ctrl+Enter** (lo escrito va a todas las celdas; una fórmula se mueve en cada una como al
  copiarla; con la validación de datos se avisa igual que al escribir); el formato de la barra, los estilos de celda;
  ocultar filas o columnas; formato condicional y validación de datos (hasta 100 áreas, lo que acepta una regla); las
  estadísticas de la barra de estado (una celda en dos áreas cuenta una vez).
- **Lo que no** (como Excel, avisa «Este comando no se puede usar con varias áreas elegidas» en lugar de hacerse en
  una sola): copiar, cortar y pegar, combinar, insertar o eliminar filas, columnas o celdas, alto y ancho, mostrar
  filas o columnas, rellenar, ordenar y filtrar, vínculo, tabla, agrupar y subtotales, Autosuma, gráfico, tabla
  dinámica, segmentación, definir nombre, área de impresión y zoom a la selección (lista en `commands.ts`,
  `SINGLE_AREA_ONLY`).
- **Diferencias con Excel.** No están las opciones «Notas» ni «Matriz actual» (la hoja todavía no tiene notas ni
  fórmulas de matriz). Copiar varias áreas que comparten filas o columnas, que Excel sí permite, aquí avisa. Con
  muchas áreas separadas, el formato no agranda el alto de las filas. En el teléfono no hay Ctrl+clic: las varias
  áreas llegan con Ir a especial.

### 2.26 Dividir ventana (Fase 4)

✅ En la hoja: Vista → **Dividir ventana** (`SplitView.tsx`, `model/split.ts`). Como Excel, divide arriba y a la
izquierda de la celda activa: desde la primera fila que se ve, solo a la izquierda; desde la primera columna, solo
arriba; desde la primera celda que se ve, en cuatro por la mitad. Nada se mueve en la pantalla al dividir.

- **Los paneles** son cuadrículas completas (todo lo de la hoja se ve igual en cada uno). Los de una misma fila se
  desplazan juntos hacia arriba y abajo, y los de una misma columna, hacia los lados. Los títulos de columnas van solo
  arriba y los de filas solo a la izquierda.
- **Lo elegido es uno solo.** El panel donde se hizo clic queda activo: es el que sigue a la celda activa al moverse con
  el teclado y donde se escribe; un clic en otro panel termina lo que se escribía, como al elegir otra celda.
- **Las barras** se arrastran (se ve la línea mientras), o se mueven con las flechas (Mayús, de 50 en 50); doble clic o
  Suprimir quita una. Llevada hasta el borde, se quita: cerca del principio queda lo del otro panel, como en Excel. Lo
  que se ve en el panel de abajo o de la derecha se queda en su lugar al mover la barra.
- **Inmovilizar y dividir no van juntos**: con filas o columnas inmovilizadas, Dividir avisa que primero hay que
  movilizarlas; inmovilizar quita la división.
- **Diferencias con Excel.** La división es de quien la hace y dura mientras el libro está abierto (en Excel se guarda en
  el archivo; aquí no se escribe en XLSX). Inmovilizar con la ventana dividida inmoviliza en la celda activa, no donde
  estaba la barra. F6 no cambia de panel. Cada panel tiene sus dos barras de desplazamiento.

### 2.27 Vistas personalizadas (Fase 4)

✅ En la hoja: Vista → **Vistas personalizadas** (`CustomViewsDialog.tsx`; servidor en `app/sheets/views.py` y las
operaciones `view_add`, `view_show`, `view_delete` y `views_restore`). Como el cuadro de Excel: la lista de vistas del
libro con **Mostrar**, **Agregar…**, **Eliminar** y **Cerrar**.

- **Qué guarda una vista** (con su nombre, hasta 60 caracteres, sin distinguir mayúsculas): la hoja activa, el zoom, las
  líneas de cuadrícula, los títulos y «Mostrar fórmulas»; de cada hoja, la celda activa, lo elegido, la primera celda
  que se ve y las filas o columnas inmovilizadas. Con las dos casillas de Excel (las dos marcadas al empezar), también
  **las filas y columnas ocultas con el filtro de la hoja** y **la configuración de impresión**. Lo de la página lo
  manda la página; lo de cada hoja lo toma el servidor de cómo está guardada.
- **Mostrar** pone todo como estaba. El filtro se vuelve a aplicar a los datos de ahora (una fila nueva que no pasa el
  filtro queda oculta), y si la vista no tenía filtro, se quita. Lo de cada hoja se deshace con un solo Ctrl+Z (el
  zoom y lo que se muestra no, como en Excel, donde mostrar una vista no se puede deshacer). Mostrar quita la división
  de la ventana.
- **Agregar** con un nombre que ya existe pregunta antes de reemplazarla; **Eliminar** pide confirmar. Agregar,
  reemplazar y eliminar se deshacen (Historial: «Vistas»). Hasta 50 vistas por libro.
- **Las vistas son del libro**: las ve todo el que lo abre, se guardan con él y se copian al duplicarlo (con sus hojas
  nuevas). Una hoja eliminada se salta al mostrar; si la hoja activa de la vista ya no existe o está oculta, se queda la
  de ahora y se avisa. Quien solo puede ver el libro no las usa (mostrar una cambia las hojas).
- **Diferencias con Excel.** Guardan posiciones: si después se insertan filas o columnas, la vista se aplica en las
  mismas posiciones (se recorta a lo que mide la hoja). No guardan qué hojas están ocultas ni el tamaño de la ventana.
  En Excel no se pueden usar si el libro tiene tablas; aquí sí (si el filtro de la vista se encima con una tabla, se
  deja como está). Todavía no se leen ni se escriben en XLSX (`customWorkbookViews`): al exportar no van en el archivo.

### 2.28 Símbolo, casillas e imagen en celda (Fase 4)

✅ **Insertar → Símbolo** (`SymbolDialog.tsx`, `model/symbols.ts`): siete grupos (comunes, monedas, flechas,
matemáticas, letras griegas, puntuación, marcas y formas), búsqueda por nombre en español o inglés (sin acentos) o por
código (`U+20AC` o `20ac`; un código que no está en la lista también se puede insertar), los usados hace poco (se
recuerdan en este navegador) y la vista del elegido con su código. «Insertar» o doble clic lo agrega al final de la
celda activa (o de lo que se escribe) y el cuadro se queda abierto, como en Excel. Diferencia: Excel lo pone donde está
el cursor y deja la celda en edición; aquí se guarda enseguida al final del texto (Ctrl+Z lo quita).

✅ **Insertar → Casilla de verificación**: como las casillas de Excel 365, es un formato de la celda (`cb`). VERDADERO se
ve marcada; FALSO o vacía, sin marcar; otro valor (o una fórmula) se ve como siempre. Las celdas vacías elegidas quedan
en FALSO (las que ya se cargaron, hasta 5,000 por área). Un clic en la casilla o **Espacio** la cambia; con varias
elegidas, si alguna está sin marcar se marcan todas y si no, se desmarcan todas. Las fórmulas las usan como cualquier
lógico (`=CONTAR.SI(B1:B3,VERDADERO)`). «Borrar formatos» la quita y deja el valor. En XLSX van los valores (VERDADERO o
FALSO); la casilla misma de Excel 365 todavía no se escribe ni se lee.

✅ **Insertar → Imagen → Imagen en celda** (`im`): la imagen se revisa en el servidor como las demás (formatos, tamaño,
sin metadatos) y queda dentro de la celda activa, ajustada sin deformarse, con el nombre del archivo como texto
alternativo. Se mueve con la celda al ordenar, copiar o insertar filas. Todavía no se escribe en XLSX (Excel la guarda
como datos enriquecidos) ni se imprime.

🔧 **Ecuación, Dibujo (tinta) y Diagrama (SmartArt)** siguen como «Próximamente»: necesitan un editor propio y se dejan
para después de cerrar la fase.

### 2.29 Colores alternos (Fase 4)

✅ **Formato → Colores alternos** (`AlternatingColorsDialog.tsx`, `model/banding.ts`), como en Hojas de cálculo de
Google: el rango (con una sola celda elegida, la región de datos que la rodea, como «Crear tabla»), si lleva encabezado
y pie, ocho estilos predeterminados o colores propios (encabezado, color 1, color 2 y pie) y la vista previa. Se hace con
reglas de formato condicional (`=MOD(ROW(),2)=…` para las filas y `=TRUE` para el encabezado y el pie, con el texto en
el color que se lee mejor sobre cada relleno), así que se ve igual en la hoja, al imprimir y en XLSX y ODS, y se puede
cambiar en «Administrar reglas». Va por la paridad de la fila, así que sigue alternando al insertar o borrar filas.
Aplicar otra vez reemplaza los colores alternos que ya tenía el rango; «Quitar colores alternos» los quita; Ctrl+Z
deshace. Diferencias con Google: allá es un objeto propio que crece con los datos y aquí son reglas en un rango fijo
(como hace Excel); y el color de las filas no tapa el relleno de una celda con formato condicional de mayor prioridad.

🔧 **Diseño de página → Fondo** (una imagen detrás de las celdas) sigue como «Próximamente».

### 2.30 Comprobar accesibilidad (Fase 4)

✅ **Revisar → Comprobar accesibilidad** (también en Herramientas; `backend/app/sheets/accessibility.py`,
`GET /api/workbooks/{id}/accessibility`, `AccessibilityDialog.tsx`), como el comprobador de Excel. El servidor revisa
todas las hojas visibles (no solo lo que se cargó en pantalla) y devuelve, los errores primero:

| Clase | Qué busca |
|---|---|
| Error | Imágenes, formas, íconos y gráficos sin texto alternativo; imágenes en celda sin texto alternativo; tablas sin fila de encabezado |
| Advertencia | Texto difícil de leer (color de fuente con contraste menor de 4.5 a 1 contra su relleno o contra blanco; 3 a 1 en texto grande, como WCAG 2 AA); celdas combinadas; vínculos que muestran la dirección en lugar de decir a dónde llevan |
| Sugerencia | Hojas con nombre predeterminado («Hoja 1», «Sheet1») |

El cuadro dice cuántos hay de cada clase, los agrupa con por qué importa y cómo arreglarlo, e «Ir» lleva a la celda, al
rango o a la hoja (y elige el objeto si está en la hoja abierta). «Volver a comprobar» lo calcula otra vez. Solo
informa: no cambia nada. Funciona también con permiso de solo lectura. Hasta 500 casos (si hay más, lo dice).
Diferencias con Excel: es un cuadro (no un panel que se queda abierto ni la revisión mientras se trabaja); no revisa
el orden de lectura de los objetos, las filas vacías en tablas ni los colores de las reglas de formato condicional.

### 2.31 Herramientas de datos (Fase 5)

Cada una es una operación del motor (`ops.py`): se valida y se aplica en el servidor, recalcula, se deshace completa y
queda en el historial como «Herramientas de datos». Los cuadros solo preparan la operación.

| Herramienta | Cómo funciona |
|---|---|
| ✅ **Quitar duplicados** (Datos y Diseño de tabla; `remove_duplicates`) | Se eligen las columnas que se comparan y si hay encabezados. Compara lo que se ve, sin distinguir mayúsculas (como Excel), deja la primera fila de cada grupo y dice cuántas quitó y cuántas únicas quedan. Dentro de una tabla usa sus filas de datos, sin los totales. Avisa si hay datos al lado que no se moverán. No trabaja con filas ocultas o filtradas ni con celdas combinadas: lo dice, en lugar de borrar algo que no se ve |
| ✅ **Texto en columnas** y **Dividir texto en columnas** (`text_to_columns`) | Por separadores (tabulación, punto y coma, coma, espacio u otro; consecutivos como uno; calificador de texto) o de ancho fijo; propone el separador que mejor parte los datos. Vista previa con el formato de cada columna: General, Texto (conserva «007») o No importar. Pregunta antes de reemplazar datos del destino |
| ✅ **Recortar espacios** (`clean_text`) | Quita los espacios de las orillas y deja uno entre palabras, en todas las áreas elegidas. No toca fórmulas |
| ✅ **Limpieza automática** (`GET …/cleanup` + `clean_text`) | Revisa el rango y dice qué encontró: espacios de más, saltos de línea y caracteres invisibles, números guardados como texto y filas repetidas. **Nada cambia sin que la persona lo acepte**, un arreglo a la vez. Los códigos con cero a la izquierda («007») o de 16 dígitos o más nunca se convierten en números. No usa IA |
| ✅ **Estadísticas de columna** (`GET …/column-stats`) | Con datos, vacías, valores distintos, los más frecuentes y, con números, suma, promedio, mediana, mínimo y máximo, columna por columna. Funciona con permiso de solo lectura |
| ✅ **Consolidar** (`consolidate`) | Las 11 funciones de Excel sobre hasta 64 referencias de cualquier hoja del libro, por posición o por rótulos (fila superior, columna izquierda). Escribe valores. Pregunta antes de reemplazar y no deja escribir encima de los datos de origen |
| ✅ **Relleno rápido** (Ctrl+E; `model/flashfill.ts`) | Aprende de uno o varios ejemplos ya escritos en la columna: palabras de otras columnas, iniciales, mayúsculas, sin acentos y textos fijos. Solo acepta un patrón que da exactamente todos los ejemplos; si no lo hay, lo dice y no escribe nada. Llena las filas vacías del bloque (hasta 10,000 filas). No usa IA |

Diferencias con Excel: Relleno rápido no propone mientras se escribe (se pide con Ctrl+E) y no reconoce patrones con
operaciones, fechas reordenadas por significado o partes de un número; Consolidar no crea vínculos con los datos de
origen («Próximamente») ni abre otros libros; en Texto en columnas el ancho fijo se escribe con números, sin arrastrar
líneas, y las fechas se reconocen con la configuración regional del libro.

🔧 **Transformar datos** y **Actualizar conexiones** siguen como «Próximamente»: necesitan conexiones guardadas (un
origen que se pueda volver a leer, con sus credenciales) y un editor de pasos; se harán sobre `app/ingestion` y
`app/integrations`. Hoy «Obtener datos» importa archivos una vez.

### 2.32 IA en la hoja y ortografía (Fase 6)

**El orden siempre es el mismo:** primero las reglas y el motor de cálculo; solo si no entienden la petición, o para
redactar, el modelo que permita el plan, a través de `app/ai_gateway.py` (presupuesto, límites, caché y registro de
costos). Sin una clave de proveedor en el servidor todo funciona con reglas y la página dice «Calculado con reglas, sin
usar un modelo de IA».

| Función | Cómo funciona |
|---|---|
| ✅ **Preguntar** y **Fórmula** (`ask.py`) | «¿Cuánto vendió Norte en marzo?» se convierte en una fórmula sobre las columnas de la persona y la respuesta es lo que esa fórmula calcula. Suma, promedio, mínimo, máximo, mediana, contar y distintos, con filtros por valor, comparación, mes o año; «qué zona vendió más», por mes; y cuentas por fila («venta menos costo», «aumenta 10 %»). En español e inglés. **Si no entiende toda la petición lo dice y da ejemplos: no adivina** |
| ✅ **Analizar** (`insights.py`) | Resumen, tendencia mensual, grupo mayor y menor, valores muy lejanos (regla de Tukey, tres rangos intercuartiles), relación entre columnas y problemas de calidad, cada uno con «Ver» para ir al rango |
| ✅ **Limpiar** (`cleaning.py`) | Espacios, números guardados como texto, el mismo nombre escrito de varias formas y filas repetidas, con ejemplos de antes y después. Se aplica solo lo marcado |
| ✅ **Informe** (`report.py`) | Una hoja nueva con indicadores, tablas y gráficos. Las cifras son fórmulas: siguen a los datos |
| ✅ **Explicar** (`explain.py`) | Qué hace una fórmula, qué lee y sus pasos; por qué da error; o qué lugar ocupa un valor en su columna |
| ✅ **Cambios hechos por IA** | Quién pidió, quién autorizó, con qué motor y si se aplicó, descartó, venció o deshizo (las últimas 200 por libro) |

**Autorización.** `POST …/ai` nunca cambia el libro: guarda la propuesta en `workbook_ai_runs` (migración `0032`, con
RLS). `POST …/ai/{id}/apply` exige permiso de edición, aplica las operaciones por el motor de siempre (validación,
límites, recálculo, deshacer) y rechaza la propuesta si el libro cambió desde que se calculó. Un Observador puede
preguntar, pero no aplicar. Cada petición cuenta en el límite mensual de consultas del plan, con un máximo de 60 por
persona y hora, y queda en la auditoría.

**Lo que recibe el modelo.** Nombres, tipos y rangos de las columnas, y hechos ya calculados (que pueden incluir nombres
de grupos, como «Norte»). Nunca las filas. Los valores distintos de las columnas de categorías solo se envían si la
persona lo permite en ese momento, para encontrar sinónimos, y el modelo solo puede agrupar valores que existen.

**Lo que contesta el modelo se revisa.** Una fórmula tiene que leerse, usar funciones y hojas que existen y no incluir su
propia celda; la calcula la hoja. De un texto se quitan las frases con cifras que no están en los hechos (`guard.py`), y
lo que redactó se marca «Redactado por IA».

**Ortografía** (Revisar y Herramientas; `spelling.py`): palabra por palabra como Excel, con sugerencias, Omitir, Cambiar
una o todas y Agregar al diccionario (en ese navegador). Usa los diccionarios libres de LibreOffice (español de México) y
SCOWL (inglés) en el servidor: nada se envía fuera. No revisa fórmulas, mayúsculas, palabras con números ni direcciones.

## 3. Motor de hojas: capacidades (sección 6 del documento maestro)

| Capacidad | Estado |
|---|---|
| Libros, hojas, celdas, filas, columnas, rangos, selecciones, edición | ✅ |
| Referencias A1, rangos, columnas/filas completas (`A:A`, `3:3`) y `Hoja!B2` en el cuadro de nombre | ✅ |
| Copiar y pegar, pegado especial (valores, formato, transpuesto), cortar = mover | ✅ con ajuste de referencias como Excel |
| Formatos (fuente, tamaño, negrita, cursiva, subrayado simple/doble, tachado, subíndice y superíndice, colores, bordes, alineación, ajuste, sangría, orientación del texto —girado de -90° a 90° o vertical—, reducir hasta ajustar, formatos numéricos de Excel) | ✅ viajan en XLSX, ODS, XML de Excel 2003, HTML y `.xls` |
| Estilos de celda (galería) | ✅ los 47 de Excel, con deshacer; viajan en XLSX (con su `builtinId`) y ODS (como LibreOffice) (ver 2.18) |
| Comentarios, notas | ⏳ Fase 11 |
| Agrupar y subtotales | ✅ grupos de filas y columnas hasta 7 niveles con el margen del esquema (contraer, expandir, botones de nivel, Mostrar y Ocultar detalle), Subtotales con las 11 funciones de Excel, reemplazar, saltos de página y «Quitar todos», con deshacer exacto; viaja en XLSX y ODS (y se lee de XLS) (ver 2.20) |
| Hipervínculos | ✅ páginas web, correos y lugares del libro, con información en pantalla y deshacer; viajan en XLSX, ODS, XML de Excel 2003 y HTML (ver 2.19); 🟡 la función HIPERVINCULO muestra su texto pero aún no se abre |
| Fórmulas | ✅ cálculo en el servidor, 191 funciones, referencias a tablas (`Tabla1[Monto]`, `[@Monto]`), recálculo incremental, referencias relativas/absolutas/mixtas y entre hojas, errores de Excel, modo manual |
| Ayuda al escribir fórmulas | ✅ sugerencias, sintaxis, F4, insertar función, autosuma, mostrar fórmulas, comprobar errores, evaluar fórmula paso a paso y ventana de inspección (ver 2.21); 🟡 precedentes/dependientes como lista (sin flechas) |
| Nombres definidos | ✅ del libro y de hoja, Administrador de nombres, «Definir nombre», cuadro de nombres, sugerencias, ajuste al cambiar la estructura, renombrar en las fórmulas, XLSX y ODS |
| Importar y exportar | ✅ XLSX (y XLSM sin macros), XLS (valores y formato), ODS, XML de Excel 2003, HTML, CSV, TSV, TXT, JSON, SQL; a un libro nuevo o al libro abierto |
| Impresión | ✅ configuración de página, vista previa, saltos de página, imprimir y PDF desde el navegador (XLSX conserva la configuración) |
| Guardado | ✅ automático por cambio, con estado visible (Guardado / Guardando / Sin conexión / Error) |
| Recuperación | ✅ deshacer/rehacer, papelera de libros, hojas eliminadas recuperables con deshacer, reintento sin conexión |
| Historial | ✅ lista de cambios por revisión (versiones restaurables: Fase 11) |
| Hojas grandes sin bloquear la interfaz | ✅ virtualización + lectura por bloques visibles |
| Buscar y reemplazar | ✅ en el servidor (hoja, selección o libro), comodines de Excel, fórmulas o valores, con deshacer |
| Ordenar | ✅ en el servidor, con el orden de Excel: de A a Z / de Z a A, varios niveles, por valores, color de celda o de fuente y listas personalizadas, con encabezados y deshacer exacto |
| Insertar y eliminar celdas | ✅ desplazando hacia abajo, arriba, la derecha o la izquierda, o filas y columnas completas; las fórmulas, los nombres, las combinaciones, el filtro, la validación y el formato condicional siguen a las celdas, como Excel; deshacer exacto |
| Formato condicional | ✅ los tipos de regla de Excel (valor, texto, fechas, vacías y errores, duplicados, superiores e inferiores, promedio, fórmula, escalas, barras e iconos), prioridad y «Detener si es verdad», calculado en el servidor, con deshacer exacto; viaja en XLSX (con la extensión de Excel 2010+) y ODS |
| Tablas con formato | ✅ crear desde «Insertar › Tabla» o la galería con los 60 estilos de Excel (dibujados en la cuadrícula y al imprimir), nombres de tabla y de columna como Excel, menú «Diseño de tabla» (nombre, cambiar tamaño, opciones de estilo, convertir en rango conservando el aspecto), fila de totales con su lista de funciones; siguen a sus celdas al insertar, eliminar, cortar y duplicar; referencias estructuradas (`Tabla1[Monto]`, `[@Monto]`) que siguen a la tabla y SUBTOTALES, con deshacer exacto; viajan en XLSX (al importar y al descargar) y salen con su aspecto en ODS, XML de Excel 2003 y HTML; cada tabla tiene su propio filtro con botones en sus encabezados, en el servidor y en XLSX (ver 2.16), y segmentaciones de sus columnas, también en XLSX (ver 2.24) |
| Filtrar | ✅ filtro automático en el servidor: por valores, por condición (texto, número, fecha, 10 mejores, promedio, periodos respecto a hoy), por color; varias columnas, conteo de registros, borrar y eliminar solo lo visible, deshacer exacto; viaja en XLSX y ODS; ✅ filtro avanzado (criterios con «y»/«o», calculados, en el lugar o copiando a otro lugar, solo registros únicos; también en XLSX y ODS; segmentaciones ✅ en la hoja y en XLSX, ver 2.24; vistas de filtro, personales mientras otros trabajan en la hoja: ⏳ Fase 11) |

## 4. Registro de funciones (menús)

Estados (sección 27.2 del documento maestro): ✅ probado (implementado y con pruebas) · 🟡 implementado
parcialmente · 🔧 en desarrollo (fase en curso) · ⏳ pendiente (fase del plan) · ⛔ bloqueado · 🔌 requiere integración
externa. Ninguna opción se marca «implementado» sin pruebas: se aplican los criterios de aceptación de la sección 24. «unitaria (comando)» significa que la prueba comprueba que la opción ejecuta la acción
correcta, pero esa acción de la interfaz no tiene prueba de punta a punta.

Opciones en menús: 393 (contando repetidas en varios menús) · ✅ 308 · 🟡 2 · 🔧 11 · ⏳ 72

| Menú | Opción | Estado | Verificación / nota |
|---|---|---|---|
| Archivo | Nuevo libro | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Archivo | Abrir | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Archivo | Recientes | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Archivo | Importar | ✅ Implementada | pytest (XLSX con formatos, colores del tema, fórmulas, combinadas, tamaños y tablas de Excel; XLSM sin macros; XLS 97-2003 con xlrd; ODS; XML de Excel 2003; páginas web con tablas; CSV, TSV y «.xls» que son HTML, XML o texto; archivos rechazados; límite del plan; permisos) + LibreOffice + unitaria + e2e (escritorio y teléfono) |
| Archivo | Guardar | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Archivo | Guardar como | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Archivo | Guardar una copia | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Archivo | Cambiar nombre | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Archivo | Exportar | ✅ Implementada | pytest (XLSX, ODS y XML de Excel 2003: fórmulas al formato de cada uno, resultado guardado, formatos, nombres, tablas —en XLSX como tablas de Excel; en ODS, XML y HTML con su aspecto—; CSV/TSV/TXT con protección contra inyección; JSON con tipos; SQL ejecutado en SQLite y PostgreSQL; HTML escapado) + LibreOffice abre y recalcula igual + unitaria + e2e (escritorio y teléfono) (descarga real y reimportación) |
| Archivo | Descargar | ✅ Implementada | mismo diálogo que «Exportar»: pytest + LibreOffice + unitaria + e2e (escritorio y teléfono) |
| Archivo | Compartir | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Archivo | Publicar | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Archivo | Imprimir | ✅ Implementada | e2e (escritorio y teléfono): vista previa con las páginas reales e impresión con el PDF real del navegador (2 páginas), axe + unitaria (paginación) |
| Archivo | Vista previa de impresión | ✅ Implementada | mismo diálogo que «Imprimir»: e2e (escritorio y teléfono) + unitaria (comando y paginación) |
| Archivo | Información | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Archivo | Historial de cambios | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Archivo | Versiones | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Archivo | Proteger libro | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Archivo | Inspeccionar documento | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Archivo | Configuración regional y de cálculo | ✅ Implementada | pytest (configuración regional, modo de cálculo manual y «Calcular ahora») + unitaria (comando) |
| Archivo | Mover a la papelera | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Archivo | Cuenta | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Archivo | Centro de ayuda | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Archivo | Salir a mis libros | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Inicio | Cortar | ✅ Implementada | e2e (escritorio y teléfono) + pytest. Las fórmulas que leían las celdas movidas las siguen. |
| Inicio | Copiar | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Inicio | Pegar | ✅ Implementada | e2e (escritorio y teléfono) + pytest. Ajusta las referencias relativas de las fórmulas, como Excel. |
| Inicio | Pegar solo valores | ✅ Implementada | pytest + unitaria. Con fórmulas pega el resultado calculado. |
| Inicio | Pegar solo formato | ✅ Implementada | pytest + unitaria |
| Inicio | Pegar transpuesto | ✅ Implementada | pytest + unitaria. Las referencias de las fórmulas se ajustan a su nueva posición. |
| Inicio | Copiar formato (pincel) | ✅ Implementada | pytest + unitaria |
| Inicio | Negrita | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Inicio | Cursiva | ✅ Implementada | pytest + unitaria |
| Inicio | Subrayado | ✅ Implementada | pytest + unitaria |
| Inicio | Doble subrayado | ✅ Implementada | pytest + unitaria |
| Inicio | Tachado | ✅ Implementada | pytest + unitaria |
| Inicio | Subíndice | ✅ Implementada | toda la celda, como «Formato de celdas › Fuente» de Excel (quita el superíndice): pytest (formato validado con deshacer; XLSX, ODS, XML de Excel 2003, HTML y .xls en ambos sentidos) + unitaria (comando y dibujo) + e2e (escritorio y teléfono) |
| Inicio | Superíndice | ✅ Implementada | toda la celda (quita el subíndice): pytest (XLSX, ODS, XML de Excel 2003, HTML y .xls) + unitaria + e2e (escritorio y teléfono) |
| Inicio | Alinear a la izquierda | ✅ Implementada | pytest + unitaria |
| Inicio | Centrar | ✅ Implementada | pytest + unitaria |
| Inicio | Alinear a la derecha | ✅ Implementada | pytest + unitaria |
| Inicio | Alinear arriba | ✅ Implementada | pytest + unitaria |
| Inicio | Alinear en medio | ✅ Implementada | pytest + unitaria |
| Inicio | Alinear abajo | ✅ Implementada | pytest + unitaria |
| Inicio | Ajustar texto | ✅ Implementada | pytest + unitaria |
| Inicio | Orientación del texto | ✅ Implementada | diálogo con las opciones del botón de Excel (ángulo ascendente y descendente, texto vertical, girar hacia arriba o hacia abajo) y otro ángulo de -90° a 90°, con vista previa; alineación «General» según el ángulo como Excel: pytest (girado y vertical son una sola propiedad; códigos textRotation; XLSX, ODS con grados, radianes y texto de cabeza avisado, XML de Excel 2003, HTML y .xls; LibreOffice en ambos sentidos) + unitaria (caja del texto girado, alineación, diálogo en es/en) + e2e (escritorio y teléfono) (45°, ángulo propio, vertical, axe y recargar) |
| Inicio | Reducir hasta ajustar | ✅ Implementada | la letra se achica hasta que el texto cabe (el girado también a lo alto; «Ajustar texto» tiene prioridad); no invade las celdas vecinas: pytest (XLSX, ODS, XML de Excel 2003 y .xls; LibreOffice) + unitaria (escala) + e2e (escritorio y teléfono) (la letra se achica, deshacer y recargar) |
| Inicio | Aumentar sangría | ✅ Implementada | pytest + unitaria |
| Inicio | Disminuir sangría | ✅ Implementada | pytest + unitaria |
| Inicio | Combinar celdas | ✅ Implementada | pytest + unitaria |
| Inicio | Separar celdas | ✅ Implementada | pytest + unitaria |
| Inicio | Aumentar decimales | ✅ Implementada | pytest + unitaria |
| Inicio | Disminuir decimales | ✅ Implementada | pytest + unitaria |
| Inicio | Estilos de celda | ✅ Disponible | `test_spreadsheet_cell_styles.py`, `test_spreadsheet_cell_styles_files.py`, `CellStyleGallery.test.tsx`, `cellStyles.test.ts`, e2e «cell styles» |
| Inicio | Formato condicional | ✅ Implementada | pytest (los tipos de regla de Excel con sus formatos, prioridad y «Detener si es verdad», fórmulas desde la celda activa, superiores, promedio, duplicados, escalas, barras e iconos calculados en el servidor; las reglas viajan al insertar, eliminar, copiar, rellenar, mover, renombrar y duplicar, con deshacer exacto; «Borrar todo» las quita; límites; Observador y otra organización; XLSX con la extensión de Excel 2010+ y ODS en ambos sentidos, comprobado con LibreOffice) + unitaria (modelo, reglas rápidas, galerías, cuadro de regla y administrador) + e2e (escritorio y teléfono) (regla rápida, galerías, regla de fórmula, administrador, deshacer, recargar y borrar, axe) |
| Inicio | Dar formato como tabla | ✅ Implementada | e2e (escritorio y teléfono): galería dentro de una tabla con su estilo marcado, otro estilo y deshacer + Vitest (60 estilos por grupo, muestras con su propio estilo, «Ninguno», flechas) + pytest |
| Inicio | Insertar celdas… | ✅ Implementada | diálogo «Insertar celdas» como Excel (desplazar hacia la derecha o hacia abajo, toda la fila o toda la columna; propone según la forma de la selección; filas o columnas completas sin preguntar; Ctrl++): pytest (solo se mueven las celdas de la franja; fórmulas de todas las hojas, nombres, combinaciones, filtro, validación y formato condicional las siguen; la hoja crece lo justo; partir una combinación o el filtro se rechaza; edición en paralelo; deshacer exacto) + unitaria (propuesta, operaciones y diálogo en es/en) + e2e (escritorio y teléfono) (hacia abajo desde el menú con axe, fila completa sin preguntar, deshacer y recargar) |
| Inicio | Insertar fila arriba | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Inicio | Insertar fila abajo | ✅ Implementada | pytest + unitaria |
| Inicio | Insertar columna a la izquierda | ✅ Implementada | pytest + unitaria |
| Inicio | Insertar columna a la derecha | ✅ Implementada | pytest + unitaria |
| Inicio | Eliminar celdas… | ✅ Implementada | diálogo «Eliminar celdas» como Excel (desplazar hacia la izquierda o hacia arriba, toda la fila —solo las visibles con el filtro— o toda la columna; Ctrl+-): pytest (lo que solo leía esas celdas queda #REF! y los rangos se encogen; deshacer exacto, también de los #REF!) + unitaria + e2e (escritorio y teléfono) (Ctrl+- hacia la izquierda con las fórmulas que se corren, recargar) |
| Inicio | Eliminar filas | ✅ Implementada | pytest + unitaria |
| Inicio | Eliminar columnas | ✅ Implementada | pytest + unitaria |
| Inicio | Alto de fila… | ✅ Implementada | pytest + unitaria |
| Inicio | Ancho de columna… | ✅ Implementada | pytest + unitaria |
| Inicio | Ocultar filas | ✅ Implementada | pytest + unitaria |
| Inicio | Mostrar filas | ✅ Implementada | pytest + unitaria |
| Inicio | Ocultar columnas | ✅ Implementada | pytest + unitaria |
| Inicio | Mostrar columnas | ✅ Implementada | pytest + unitaria |
| Inicio | Autosuma | ✅ Implementada | e2e (escritorio y teléfono) (una celda: propone el rango de números de arriba o de la izquierda) + unitaria (con un rango: una SUMA debajo de cada columna) |
| Inicio | Relleno rápido | ✅ Implementada | e2e (Ctrl+E y menú; escritorio y teléfono) + unitaria (patrones, sin patrón) |
| Inicio | Buscar | ✅ Implementada | pytest (comodines ? * ~ como Excel, mayúsculas, toda la celda, en fórmulas o en valores con su formato, hoja / selección / libro sin hojas ocultas, por filas o por columnas, permisos y aislamiento; patrones que no se vuelven lentos) + unitaria (orden, vuelta al final, panel con Ctrl+F) + e2e (escritorio y teléfono) (siguiente y anterior, buscar todos en el libro, ir a otra hoja, axe) |
| Inicio | Reemplazar | ✅ Implementada | pytest (reemplazar todos con deshacer y rehacer, solo la celda actual, toda la celda, todo el libro sin hojas ocultas, se vuelve a interpretar y recalcular, conserva el apóstrofo, no rompe fórmulas, sin coincidencias no cambia nada, el Observador no puede) + unitaria + e2e (escritorio y teléfono) (Ctrl+H, reemplazar uno y todos, deshacer) |
| Inicio | Ordenar de A a Z | ✅ Implementada | pytest (orden de Excel: números, texto, lógicos, errores y vacías al final; texto carácter por carácter, acentos y mayúsculas como desempate, ñ en español; estable; fórmulas que viajan con su fila; filas ocultas en su lugar; deshacer y rehacer exactos) + unitaria + e2e (escritorio y teléfono) (una celda ordena su bloque de datos sin el encabezado, deshacer, persistencia) |
| Inicio | Ordenar de Z a A | ✅ Implementada | pytest (de Z a A con las vacías al final, como Excel) + unitaria + e2e (escritorio y teléfono) (advertencia con datos junto a la selección: ampliar o seguir solo con ella) |
| Inicio | Ordenar | ✅ Implementada | pytest (varios niveles, por color de celda o de fuente, listas personalizadas, mayúsculas, de izquierda a derecha, combinadas rechazadas, límites, Observador y otra organización) + unitaria (diálogo, niveles repetidos, listas) + e2e (escritorio y teléfono) (dos niveles, axe) |
| Inicio | Filtrar | ✅ Implementada | pytest (activar y quitar con deshacer; por valores con lista y vacías; 18 condiciones de texto, número y fecha con comodines; 10 mejores, promedio, color, fechas respecto a hoy; varias columnas; filas ocultas a mano aparte; ordenar, insertar y eliminar con filtro; borrar y dar formato solo a lo visible; permisos y aislamiento; importar y exportar el filtro en XLSX y ODS como Excel y LibreOffice, comprobado con LibreOffice) + unitaria (modelo, ventana, conteo) + e2e (escritorio y teléfono) (botones en los títulos, por valores y por condición, eliminar solo lo visible, ordenar desde el botón, recargar, axe) |
| Inicio | Rellenar hacia abajo | ✅ Implementada | pytest + unitaria. Ajusta las referencias relativas; las absolutas ($A$1) se conservan. |
| Inicio | Rellenar hacia la derecha | ✅ Implementada | pytest + unitaria. Ajusta las referencias relativas; las absolutas ($A$1) se conservan. |
| Inicio | Ir a… | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Inicio | Ir a especial | ✅ Disponible (ver 2.25): el cuadro con las opciones de Excel (sin Notas ni Matriz actual); lo encontrado queda como selección de varias áreas | `test_spreadsheet_special.py`, `GoToSpecialDialog.test.tsx`, `model/areas.test.ts`, e2e «go to special and several areas» |
| Inicio | Seleccionar fórmulas, constantes, celdas con formato condicional y con validación | ✅ Disponible (ver 2.25): Ir a especial directo, con todos los tipos y todas las reglas | `commands.test.ts`, e2e «go to special and several areas» |
| Hoja | Selección de varias áreas (Ctrl+clic, Ctrl+Enter) | ✅ Disponible (ver 2.25): Suprimir, formato, estilos, ocultar, formato condicional, validación y Ctrl+Enter en todas; lo que necesita un solo rango avisa | `model/areas.test.ts`, `commands.test.ts`, `test_spreadsheet_special.py`, e2e «go to special and several areas» |
| Inicio | Seleccionar objetos | ✅ Disponible | `test_spreadsheet_drawings.py`, `model/drawings.test.ts`, `commands.test.ts`, e2e «drawing objects» (marco de selección) |
| Inicio | Borrar todo | ✅ Implementada | pytest + unitaria |
| Inicio | Borrar contenido | ✅ Implementada | pytest + unitaria |
| Inicio | Borrar formato | ✅ Implementada | pytest + unitaria |
| Insertar | Nueva hoja | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Insertar | Insertar fila arriba | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Insertar | Insertar columna a la izquierda | ✅ Implementada | pytest + unitaria |
| Insertar | Tabla | ✅ Implementada | e2e (escritorio y teléfono): región propuesta desde una celda, encabezados adivinados, colores del estilo, referencia `Tabla1[Cantidad]` y recargar + Vitest (cuadro, rango de otra hoja rechazado, error del servidor) + pytest |
| Insertar | Tabla dinámica | ✅ Disponible | e2e «pivot tables» (escritorio y teléfono): desde una celda en hoja nueva, axe en el cuadro y en la lista de campos + `PivotDialogs.test.tsx` (hoja nueva, hoja existente con «Reemplazar», origen rechazado, mover) + `test_spreadsheet_pivots.py` |
| Insertar | Gráfico | ✅ Disponible | `test_spreadsheet_charts.py`, `model/charts.test.ts`, `commands.test.ts`, e2e «charts» (desde una celda, recomendados con axe, «Próximamente» en lo pendiente) |
| Insertar | Gráfico dinámico | ✅ Disponible | unitaria (comando, modelo y aviso del gráfico vacío) + pytest + e2e con axe en escritorio y teléfono |
| Insertar | Segmentaciones | ✅ Disponible | e2e «slicers»: fuera de una tabla o tabla dinámica avisa + `Slicers.test.tsx` + unitaria (comando) + pytest |
| Insertar | Imagen | ✅ Disponible | `test_spreadsheet_drawings.py`, `model/drawings.test.ts`, `commands.test.ts`, e2e «drawing objects» (elegir el archivo, recargar) |
| Insertar | Imagen en celda | ✅ Disponible (ver 2.28): la imagen (revisada en el servidor) queda dentro de la celda activa, ajustada sin deformarse, con su texto alternativo; todavía no en XLSX | `test_spreadsheet_checkbox.py`, e2e «insert a symbol, checkboxes…» |
| Insertar | Imagen sobre celdas | ✅ Disponible | igual que «Imagen»: `test_spreadsheet_drawings.py`, `model/drawings.test.ts`, `commands.test.ts`, e2e «drawing objects» |
| Insertar | Formas | ✅ Disponible | `test_spreadsheet_drawings.py`, `model/drawings.test.ts`, `commands.test.ts`, e2e «drawing objects» (galería con axe, dibujar arrastrando y escribir) |
| Insertar | Íconos | ✅ Disponible | `test_spreadsheet_drawings.py`, `model/drawings.test.ts`, `commands.test.ts`, e2e «drawing objects» (buscar «estrella», axe) |
| Insertar | Dibujo | 🔧 Próximamente (ver 2.28: queda para después) | — |
| Insertar | Diagrama | 🔧 Próximamente (ver 2.28: queda para después) | — |
| Insertar | Cuadro de texto | ✅ Disponible | `test_spreadsheet_drawings.py`, `model/drawings.test.ts`, `commands.test.ts`, e2e «drawing objects» (insertar con Intro y escribir) |
| Insertar | Hipervínculo | ✅ Disponible | `test_spreadsheet_links.py`, `test_spreadsheet_links_files.py`, `LinkDialog.test.tsx`, `commands.test.ts`, e2e «hyperlinks» |
| Insertar | Comentario | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Insertar | Nota | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Insertar | Casilla de verificación | ✅ Disponible (ver 2.28): formato de la celda; VERDADERO marcada, FALSO o vacía sin marcar; clic o Espacio la cambian (varias a la vez como Excel); en XLSX van los valores | `test_spreadsheet_checkbox.py`, `commands.test.ts`, e2e «insert a symbol, checkboxes…» |
| Insertar | Lista desplegable | ✅ Implementada | abre «Validación de datos» con «Lista»: pytest (elementos escritos o de una fila o columna, como se ven; elegir escribe un valor que está en la lista) + unitaria + e2e (escritorio y teléfono) (flecha, Alt+↓, Fin y Enter) |
| Insertar | Función | ✅ Implementada | unitaria (comando); abre el diálogo «Insertar función», que tiene e2e |
| Insertar | Función con nombre | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Insertar | Formulario | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Insertar | Símbolo | ✅ Disponible (ver 2.28): grupos, búsqueda por nombre (español e inglés, sin acentos) o código U+, usados recientemente | `SymbolDialog.test.tsx`, e2e «insert a symbol, checkboxes…» |
| Insertar | Ecuación | 🔧 Próximamente (ver 2.28: queda para después) | — |
| Insertar | Encabezado | ✅ Implementada | «Configurar página» → Encabezado y pie, con códigos de página, total, fecha, hora, hoja y libro: pytest (operación con deshacer, ajuste al insertar/eliminar, XLSX y LibreOffice) + unitaria + e2e (escritorio y teléfono) (pie «Página X de Y») |
| Insertar | Pie de página | ✅ Implementada | «Configurar página» → Encabezado y pie: pytest (operación con deshacer, ajuste al insertar/eliminar, XLSX y LibreOffice) + unitaria + e2e (escritorio y teléfono) |
| Insertar | Chips inteligentes | ⏳ Pendiente · Fase 8 (Bases de datos) | — |
| Insertar | Elementos interactivos | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Diseño de página | Temas | 🔧 Próximamente | Necesita referencias al tema en las celdas (ver sección 7) |
| Diseño de página | Colores | 🔧 Próximamente | Necesita referencias al tema en las celdas (ver sección 7) |
| Diseño de página | Fuentes | 🔧 Próximamente | Necesita referencias al tema en las celdas (ver sección 7) |
| Diseño de página | Efectos | 🔧 Próximamente | Necesita referencias al tema en las celdas (ver sección 7) |
| Diseño de página | Márgenes | ✅ Implementada | «Configurar página» → Márgenes (normales, anchos, estrechos o a la medida, centrado): pytest (operación con deshacer, ajuste al insertar/eliminar, XLSX y LibreOffice) + unitaria |
| Diseño de página | Orientación de página | ✅ Implementada | pytest (operación con deshacer, ajuste al insertar/eliminar, XLSX y LibreOffice) + unitaria + e2e (escritorio y teléfono) (horizontal) |
| Diseño de página | Tamaño de papel | ✅ Implementada | Carta, Oficio, Tabloide, A3, A4, A5: pytest (operación con deshacer, ajuste al insertar/eliminar, XLSX y LibreOffice) + unitaria |
| Diseño de página | Área de impresión | ✅ Implementada | la selección, como Excel (con deshacer): pytest (operación con deshacer, ajuste al insertar/eliminar, XLSX y LibreOffice) + unitaria + e2e (escritorio y teléfono) |
| Diseño de página | Saltos de página | ✅ Implementada | empieza una página en la celda activa: pytest (operación con deshacer, ajuste al insertar/eliminar, XLSX y LibreOffice) + unitaria + e2e (escritorio y teléfono) (salto manual en la vista de saltos) |
| Diseño de página | Escala | ✅ Implementada | porcentaje de escala: pytest (operación con deshacer, ajuste al insertar/eliminar, XLSX y LibreOffice) + unitaria (escala en la paginación) |
| Diseño de página | Ajustar a página | ✅ Implementada | ajustar a N páginas de ancho por M de alto (solo reduce): pytest (operación con deshacer, ajuste al insertar/eliminar, XLSX y LibreOffice) + unitaria (ajuste en la paginación) |
| Diseño de página | Fondo | 🔧 Próximamente | Necesita referencias al tema en las celdas (ver sección 7) |
| Diseño de página | Líneas de cuadrícula | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Diseño de página | Encabezados de filas y columnas | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Diseño de página | Alinear objetos | ✅ Disponible | `test_spreadsheet_drawings.py`, `model/drawings.test.ts`, `commands.test.ts`, e2e «drawing objects» (alinear arriba desde el panel Formato) |
| Diseño de página | Agrupar objetos | ✅ Disponible | `test_spreadsheet_drawings.py`, `model/drawings.test.ts`, `commands.test.ts`, e2e «drawing objects» (Ctrl+clic en el panel de selección y agrupar) |
| Diseño de página | Desagrupar objetos | ✅ Disponible | `test_spreadsheet_drawings.py`, `model/drawings.test.ts`, `commands.test.ts`, e2e «drawing objects» |
| Diseño de página | Panel de selección | ✅ Disponible | `test_spreadsheet_drawings.py`, `model/drawings.test.ts`, `commands.test.ts`, e2e «drawing objects» (orden, ocultar y mostrar, axe) |
| Fórmulas | Insertar función | ✅ Implementada | e2e (escritorio y teléfono): buscar, ver la sintaxis e insertar + unitaria |
| Fórmulas | Biblioteca de funciones | ✅ Implementada | unitaria (comando); abre el diálogo «Insertar función», que tiene e2e |
| Fórmulas | Usadas recientemente | ✅ Implementada | unitaria (comando). Las recientes se recuerdan en este navegador. |
| Fórmulas | Financieras | ✅ Implementada | unitaria (comando); abre «Insertar función» filtrado por esa categoría |
| Fórmulas | Lógicas | ✅ Implementada | unitaria (comando); abre «Insertar función» filtrado por esa categoría |
| Fórmulas | Texto | ✅ Implementada | unitaria (comando); abre «Insertar función» filtrado por esa categoría |
| Fórmulas | Fecha y hora | ✅ Implementada | unitaria (comando); abre «Insertar función» filtrado por esa categoría |
| Fórmulas | Búsqueda y referencia | ✅ Implementada | unitaria (comando); abre «Insertar función» filtrado por esa categoría |
| Fórmulas | Matemáticas | ✅ Implementada | unitaria (comando); abre «Insertar función» filtrado por esa categoría |
| Fórmulas | Estadísticas | ✅ Implementada | unitaria (comando); abre «Insertar función» filtrado por esa categoría |
| Fórmulas | Ingeniería | ✅ Implementada | unitaria (comando); abre «Insertar función» filtrado por esa categoría |
| Fórmulas | Información | ✅ Implementada | unitaria (comando); abre «Insertar función» filtrado por esa categoría |
| Fórmulas | Bases de datos | ✅ Implementada | unitaria (comando); abre «Insertar función» filtrado por esa categoría |
| Fórmulas | Administrador de nombres | ✅ Implementada | pytest (crear, cambiar, renombrar también en las fórmulas, eliminar, deshacer/rehacer, ámbito, cambios de estructura, XLSX/ODS con LibreOffice) + unitaria + e2e (escritorio y teléfono) (renombrar, eliminar, ir a un nombre, axe) |
| Fórmulas | Definir nombre | ✅ Implementada | pytest (reglas y errores en el servidor) + unitaria (la selección como «Se refiere a», validación en el diálogo) + e2e (escritorio y teléfono) (desde el menú y desde el cuadro de nombres, axe) |
| Fórmulas | Referencia absoluta | ✅ Implementada | unitaria (comando y `setAllRefs`); F4 al escribir tiene e2e |
| Fórmulas | Referencia relativa | ✅ Implementada | unitaria (comando y `setAllRefs`); F4 al escribir tiene e2e |
| Fórmulas | Referencia mixta | ✅ Implementada | unitaria (comando y `setAllRefs`); F4 al escribir tiene e2e |
| Fórmulas | Rastrear precedentes | 🟡 Parcial | e2e (escritorio y teléfono) + pytest. Lista de precedentes y dependientes con botón «Ir»; todavía no dibuja flechas sobre la hoja como Excel. |
| Fórmulas | Rastrear dependientes | 🟡 Parcial | pytest + unitaria (comando); mismo diálogo que «Rastrear precedentes» (e2e). Sin flechas sobre la hoja. |
| Fórmulas | Evaluar fórmula | ✅ Disponible | `test_spreadsheet_evaluate.py`, `model/evaluate.test.ts`, `EvaluateDialog.test.tsx`, `commands.test.ts`, e2e «evaluate formula step by step» |
| Fórmulas | Comprobar errores | ✅ Implementada | e2e (escritorio y teléfono) + pytest (explica cada error y lleva a la celda) |
| Fórmulas | Mostrar fórmulas | ✅ Implementada | e2e (escritorio y teléfono) + unitaria |
| Fórmulas | Ventana de inspección | ✅ Disponible | `test_spreadsheet_watches.py`, `model/watches.test.ts`, `WatchPanel.test.tsx`, `commands.test.ts`, e2e «evaluate formula step by step» |
| Fórmulas | Calcular ahora | ✅ Implementada | pytest (recálculo completo) + unitaria (comando). Atajo F9. |
| Fórmulas | Calcular hoja | ✅ Implementada | pytest + unitaria (comando). Recalcula el libro completo (en Excel, solo la hoja activa): el resultado de la hoja es el mismo. |
| Fórmulas | Cálculo automático | ✅ Implementada | pytest + unitaria (comando) |
| Fórmulas | Cálculo manual | ✅ Implementada | pytest (modo manual: solo se recalcula con «Calcular ahora») + unitaria (comando) |
| Datos | Obtener datos | ✅ Implementada | abre «Importar datos»: pytest (como hojas nuevas o en la celda seleccionada, deshacer y rehacer, permisos, plan) + unitaria + e2e (escritorio y teléfono) |
| Datos | Importar datos | ✅ Implementada | pytest (como hojas nuevas con nombres y fórmulas que siguen a sus hojas, o en la celda seleccionada como pegar; deshacer y rehacer; coma decimal; permisos y plan) + unitaria + e2e (escritorio y teléfono) (con deshacer y axe) |
| Datos | Transformar datos | 🔧 Próximamente | Necesita conexiones guardadas y un editor de pasos (ver 2.31) |
| Datos | Actualizar conexiones | 🔧 Próximamente | Necesita conexiones guardadas y un editor de pasos (ver 2.31) |
| Datos | Ordenar de A a Z | ✅ Implementada | pytest (orden de Excel: números, texto, lógicos, errores y vacías al final; texto carácter por carácter, acentos y mayúsculas como desempate, ñ en español; estable; fórmulas que viajan con su fila; filas ocultas en su lugar; deshacer y rehacer exactos) + unitaria + e2e (escritorio y teléfono) (una celda ordena su bloque de datos sin el encabezado, deshacer, persistencia) |
| Datos | Ordenar de Z a A | ✅ Implementada | pytest (de Z a A con las vacías al final, como Excel) + unitaria + e2e (escritorio y teléfono) (advertencia con datos junto a la selección: ampliar o seguir solo con ella) |
| Datos | Ordenar | ✅ Implementada | pytest (varios niveles, por color de celda o de fuente, listas personalizadas, mayúsculas, de izquierda a derecha, combinadas rechazadas, límites, Observador y otra organización) + unitaria (diálogo, niveles repetidos, listas) + e2e (escritorio y teléfono) (dos niveles, axe) |
| Datos | Filtrar | ✅ Implementada | pytest (activar y quitar con deshacer; por valores con lista y vacías; 18 condiciones de texto, número y fecha con comodines; 10 mejores, promedio, color, fechas respecto a hoy; varias columnas; filas ocultas a mano aparte; ordenar, insertar y eliminar con filtro; borrar y dar formato solo a lo visible; permisos y aislamiento; importar y exportar el filtro en XLSX y ODS como Excel y LibreOffice, comprobado con LibreOffice) + unitaria (modelo, ventana, conteo) + e2e (escritorio y teléfono) (botones en los títulos, por valores y por condición, eliminar solo lo visible, ordenar desde el botón, recargar, axe; dentro de una tabla, quita los botones de la tabla) |
| Datos | Borrar filtro | ✅ Implementada | pytest (borra los criterios y deja los botones, con deshacer) + unitaria + e2e (escritorio y teléfono) (vuelve a mostrar todas las filas) |
| Datos | Volver a aplicar | ✅ Implementada | pytest (los datos cambiados no se vuelven a filtrar solos; «Volver a aplicar» sí, y el rango crece con las filas nuevas) + unitaria |
| Datos | Filtro avanzado | ✅ Implementada | pytest (y/o, comienza con, exacto, operadores, comodines, números, errores, filas vacías, calculados, únicos, volver a aplicar, borrar, mover con filas y columnas, criterios en otra hoja, copiar valores y formato, columnas elegidas, reemplazar, límites; XLSX y ODS con LibreOffice) + unitaria + e2e (escritorio y teléfono) |
| Datos | Vistas de filtro | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Datos | Segmentaciones | ✅ Disponible | e2e «slicers» (escritorio y teléfono, axe en los cuadros) + `Slicers.test.tsx` + unitaria (comando) + `test_spreadsheet_slicers.py` |
| Datos | Validación de datos | ✅ Implementada | pytest (los 8 tipos con sus operadores, límites y errores como Excel; solo se revisa lo escrito: pegar, rellenar e importar no; detener, advertencia e información; fórmulas escritas desde la celda activa; las reglas viajan al insertar, eliminar, copiar, rellenar, mover, renombrar y duplicar, con deshacer; «Borrar todo» las quita; límites; Observador y otra organización; XLSX y ODS en ambos sentidos, comprobado con LibreOffice) + unitaria (cuadro, ampliar o reemplazar reglas, avisos, deshacer mientras responde el servidor) + e2e (escritorio y teléfono) (lista con mensaje de entrada, aviso «Detener», círculos, Borrar todos, deshacer y recargar, axe) |
| Datos | Rodear con un círculo datos no válidos | ✅ Implementada | pytest (las celdas que no cumplen su regla, con los topes de revisión y de marcas) + unitaria (el círculo de una celda corregida se quita) + e2e (escritorio y teléfono) |
| Datos | Borrar círculos de validación | ✅ Implementada | unitaria + e2e (escritorio y teléfono) |
| Datos | Lista desplegable | ✅ Implementada | abre «Validación de datos» con «Lista»: pytest (elementos escritos o de una fila o columna, como se ven; elegir escribe un valor que está en la lista) + unitaria + e2e (escritorio y teléfono) (flecha, Alt+↓, Fin y Enter) |
| Datos | Relleno rápido | ✅ Implementada | e2e (Ctrl+E y menú; escritorio y teléfono) + unitaria (patrones, sin patrón) |
| Datos | Quitar duplicados | ✅ Implementada | e2e con axe (escritorio y teléfono) + pytest + unitaria |
| Datos | Recortar espacios | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Datos | Dividir texto en columnas | ✅ Implementada | e2e (mismo cuadro que Texto en columnas) + pytest + unitaria |
| Datos | Texto en columnas | ✅ Implementada | e2e con axe (escritorio y teléfono) + pytest + unitaria |
| Datos | Consolidar | ✅ Implementada | e2e con axe (escritorio y teléfono) + pytest + unitaria |
| Datos | Agrupar… | ✅ Disponible | Alt+Shift+→: `test_spreadsheet_outline.py`, `test_spreadsheet_outline_files.py`, `OutlineDialogs.test.tsx`, `commands.test.ts`, e2e «group and subtotals» |
| Datos | Desagrupar… | ✅ Disponible | Alt+Shift+←: `test_spreadsheet_outline.py`, `OutlineDialogs.test.tsx`, `commands.test.ts` |
| Datos | Mostrar detalle | ✅ Disponible | `test_spreadsheet_outline.py`, `model/outline.test.ts`, `commands.test.ts`, e2e «group and subtotals» |
| Datos | Ocultar detalle | ✅ Disponible | `test_spreadsheet_outline.py`, `model/outline.test.ts`, `commands.test.ts`, e2e «group and subtotals» |
| Datos | Borrar esquema | ✅ Disponible | `test_spreadsheet_outline.py`, `commands.test.ts` |
| Datos | Configuración del esquema… | ✅ Disponible | `test_spreadsheet_outline.py`, `OutlineDialogs.test.tsx`, `commands.test.ts` |
| Datos | Subtotales… | ✅ Disponible | `test_spreadsheet_subtotals.py`, `test_spreadsheet_outline_files.py`, `OutlineDialogs.test.tsx`, `commands.test.ts`, e2e «group and subtotals» |
| Datos | Relaciones | ⏳ Pendiente · Fase 8 (Bases de datos) | — |
| Datos | Administrar conexiones | ⏳ Pendiente · Fase 8 (Bases de datos) | — |
| Datos | Consultas | ⏳ Pendiente · Fase 8 (Bases de datos) | — |
| Datos | Modelo de datos | ⏳ Pendiente · Fase 8 (Bases de datos) | — |
| Datos | Análisis de hipótesis | ⏳ Pendiente · Fase 9 (Simulaciones) | — |
| Datos | Búsqueda de objetivo | ⏳ Pendiente · Fase 9 (Simulaciones) | — |
| Datos | Escenarios | ⏳ Pendiente · Fase 9 (Simulaciones) | — |
| Datos | Tablas de datos | ⏳ Pendiente · Fase 9 (Simulaciones) | — |
| Datos | Pronóstico | ⏳ Pendiente · Fase 9 (Simulaciones) | — |
| Datos | Estadísticas de columna | ✅ Implementada | e2e con axe (escritorio y teléfono) + pytest + unitaria |
| Datos | Limpieza automática | ✅ Implementada | e2e con axe (escritorio y teléfono) + pytest + unitaria |
| Revisar | Ortografía | ✅ Disponible | Diccionarios libres es-MX y en-US en el servidor; ver 2.32 |
| Revisar | Diccionario | ⏳ Pendiente | Falta una fuente de definiciones y sinónimos en español con licencia para incluirla; ver 2.32 |
| Revisar | Sinónimos | ⏳ Pendiente | Falta una fuente de definiciones y sinónimos en español con licencia para incluirla; ver 2.32 |
| Revisar | Comprobar accesibilidad | ✅ Disponible (ver 2.30): errores, advertencias y sugerencias de todo el libro en el servidor, con por qué y cómo arreglarlo, e «Ir» a cada caso | `test_spreadsheet_accessibility.py`, `commands.test.ts`, e2e «check accessibility…» |
| Revisar | Comentario | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Revisar | Respuestas | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Revisar | Menciones | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Revisar | Nota | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Revisar | Resolver comentarios | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Revisar | Proteger hoja | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Revisar | Proteger libro | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Revisar | Permisos | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Revisar | Historial de cambios | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Revisar | Inspeccionar documento | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Vista | Vista normal | ✅ Implementada | quita las líneas de página: unitaria (comando) + e2e (escritorio y teléfono) |
| Vista | Vista de impresión | ✅ Implementada | abre la vista previa de impresión (las páginas tal como se imprimen): unitaria (comando); el diálogo tiene e2e |
| Vista | Vista previa de saltos de página | ✅ Implementada | dibuja el área de impresión y dónde empieza cada página (manuales con línea continua): unitaria + e2e (escritorio y teléfono) |
| Vista | Vistas personalizadas | ✅ Disponible (ver 2.27): agregar (con impresión y filas ocultas, columnas y filtros), mostrar, reemplazar y eliminar, con deshacer; se guardan con el libro (todavía no en XLSX) | `test_spreadsheet_views.py`, `CustomViewsDialog.test.tsx`, `commands.test.ts`, e2e «custom views» |
| Vista | Acercar | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Vista | Alejar | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Vista | Zoom al 100 % | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Vista | Zoom a la selección | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Vista | Pantalla completa | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Vista | Barra de fórmulas | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Vista | Líneas de cuadrícula | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Vista | Encabezados de filas y columnas | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Vista | Símbolos del esquema | ✅ Disponible | Ctrl+8: `commands.test.ts`, e2e «group and subtotals» |
| Vista | Mostrar fórmulas | ✅ Implementada | e2e (escritorio y teléfono) + unitaria |
| Vista | Mostrar notas | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Vista | Mostrar comentarios | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Vista | Inmovilizar hasta la celda activa | ✅ Implementada | pytest + unitaria |
| Vista | Inmovilizar fila superior | ✅ Implementada | pytest + unitaria |
| Vista | Inmovilizar primera columna | ✅ Implementada | pytest + unitaria |
| Vista | Movilizar paneles | ✅ Implementada | pytest + unitaria |
| Vista | Dividir ventana | ✅ Disponible (ver 2.26): dos o cuatro paneles desde la celda activa, desplazamiento compartido por fila y columna, barras que se arrastran, se mueven con las flechas o se quitan con doble clic; no se guarda en el archivo | `model/split.test.ts`, `commands.test.ts`, e2e «split window» |
| Vista | Abrir en otra ventana | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Vista | Organizar ventanas | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Automatizar | Crear macro | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Automatizar | Grabar macro | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Automatizar | Ejecutar macro | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Automatizar | Editar macro | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Automatizar | Eliminar macro | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Automatizar | Asignar macro a un botón | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Automatizar | Crear script | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Automatizar | Ejecutar script | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Automatizar | Administrar scripts | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Automatizar | Crear automatización | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Automatizar | Programar automatización | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Automatizar | Disparadores | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Automatizar | Condiciones | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Automatizar | Acciones | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Desarrollador | Editor de scripts | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Desarrollador | Editor de código | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Desarrollador | Gestión de macros | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Desarrollador | Controles de formulario | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Desarrollador | Botones | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Desarrollador | Casillas (control) | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Desarrollador | Botones de opción | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Desarrollador | Cuadros combinados | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Desarrollador | Cuadros de lista | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Desarrollador | Barras de desplazamiento | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Desarrollador | Controles numéricos | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Desarrollador | Etiquetas | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Desarrollador | Cuadros de texto | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Desarrollador | Propiedades | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Desarrollador | Eventos | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Desarrollador | Depuración | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Desarrollador | Registros | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Desarrollador | Importar XML | ✅ Implementada | mismo diálogo que «Importar» (XML de Excel 2003): pytest + unitaria (comando) + e2e (escritorio y teléfono) |
| Desarrollador | Exportar XML | ✅ Implementada | abre «Descargar» con el XML de Excel 2003 elegido: pytest (F1C1, reimportación, LibreOffice) + unitaria (comando) + e2e (escritorio y teléfono) |
| Desarrollador | Complementos | ⏳ Pendiente · Fase 10 (Automatización) | — |
| IA | Panel de IA | ✅ Disponible | Preguntas sobre los datos; ver 2.32 |
| IA | Fórmula con lenguaje natural | ✅ Disponible | Una celda o una columna completa; ver 2.32 |
| IA | Analizar con IA | ✅ Disponible | Tendencia, líderes, valores raros, relaciones y calidad; ver 2.32 |
| IA | Limpiar datos con IA | ✅ Disponible | Se elige qué arreglar; ver 2.32 |
| IA | Generar informe con IA | ✅ Disponible | Hoja nueva con fórmulas vivas y gráficos; ver 2.32 |
| IA | Explicar con IA | ✅ Disponible | Fórmula, error, valor o rango; ver 2.32 |
| IA | Cambios hechos por IA | ✅ Disponible | Quién pidió, quién autorizó y qué pasó; ver 2.32 |
| Formato | Temas | 🔧 Próximamente | Necesita referencias al tema en las celdas (ver sección 7) |
| Formato | Formato de número | ✅ Implementada | pytest + unitaria |
| Formato | Negrita | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Formato | Cursiva | ✅ Implementada | pytest + unitaria |
| Formato | Subrayado | ✅ Implementada | pytest + unitaria |
| Formato | Tachado | ✅ Implementada | pytest + unitaria |
| Formato | Alinear a la izquierda | ✅ Implementada | pytest + unitaria |
| Formato | Centrar | ✅ Implementada | pytest + unitaria |
| Formato | Alinear a la derecha | ✅ Implementada | pytest + unitaria |
| Formato | Ajustar texto | ✅ Implementada | pytest + unitaria |
| Formato | Orientación del texto | ✅ Implementada | diálogo con las opciones del botón de Excel (ángulo ascendente y descendente, texto vertical, girar hacia arriba o hacia abajo) y otro ángulo de -90° a 90°, con vista previa; alineación «General» según el ángulo como Excel: pytest (girado y vertical son una sola propiedad; códigos textRotation; XLSX, ODS con grados, radianes y texto de cabeza avisado, XML de Excel 2003, HTML y .xls; LibreOffice en ambos sentidos) + unitaria (caja del texto girado, alineación, diálogo en es/en) + e2e (escritorio y teléfono) (45°, ángulo propio, vertical, axe y recargar) |
| Formato | Combinar celdas | ✅ Implementada | pytest + unitaria |
| Formato | Separar celdas | ✅ Implementada | pytest + unitaria |
| Formato | Formato condicional | ✅ Implementada | pytest (los tipos de regla de Excel con sus formatos, prioridad y «Detener si es verdad», fórmulas desde la celda activa, superiores, promedio, duplicados, escalas, barras e iconos calculados en el servidor; las reglas viajan al insertar, eliminar, copiar, rellenar, mover, renombrar y duplicar, con deshacer exacto; «Borrar todo» las quita; límites; Observador y otra organización; XLSX con la extensión de Excel 2010+ y ODS en ambos sentidos, comprobado con LibreOffice) + unitaria (modelo, reglas rápidas, galerías, cuadro de regla y administrador) + e2e (escritorio y teléfono) (regla rápida, galerías, regla de fórmula, administrador, deshacer, recargar y borrar, axe) |
| Formato | Colores alternos | ✅ Disponible (ver 2.29): ocho estilos o colores propios, encabezado y pie; se hacen con reglas de formato condicional, así que van a XLSX y ODS | `banding.test.ts`, `commands.test.ts`, e2e «alternating colors…» |
| Formato | Borrar formato | ✅ Implementada | pytest + unitaria |
| Herramientas | Ortografía | ✅ Disponible | Diccionarios libres es-MX y en-US en el servidor; ver 2.32 |
| Herramientas | Notificaciones | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Herramientas | Proteger hoja | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Herramientas | Comprobar accesibilidad | ✅ Disponible (el mismo que Revisar, ver 2.30) | (los mismos) |
| Herramientas | Configuración regional y de cálculo | ✅ Implementada | pytest (configuración regional, modo de cálculo manual y «Calcular ahora») + unitaria (comando) |
| Extensiones | Complementos | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Extensiones | Ejecutar macro | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Extensiones | Administrar scripts | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Ayuda | Centro de ayuda | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Ayuda | Atajos de teclado | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Ayuda | Lista de funciones | ✅ Implementada | unitaria (comando); abre el diálogo «Insertar función», que tiene e2e |
| Ayuda | Reportar un problema | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Diseño de tabla (solo dentro de una tabla) | Nombre de la tabla… | ✅ Implementada | e2e (escritorio y teléfono): las fórmulas cambian con el nombre + pytest + unitaria (comando) |
| Diseño de tabla (solo dentro de una tabla) | Cambiar tamaño de la tabla… | ✅ Implementada | e2e (escritorio y teléfono): rango rechazado con el aviso del servidor y columna nueva con su encabezado + Vitest (rango actual, regla como descripción) + pytest |
| Diseño de tabla (solo dentro de una tabla) | Resumir con tabla dinámica | ✅ Disponible | `TableDesign.test.tsx` (activa) + unitaria (comando); abre «Crear tabla dinámica» con el nombre de la tabla como origen |
| Diseño de tabla (solo dentro de una tabla) | Quitar duplicados | ✅ Implementada | unitaria (comando) + pytest |
| Diseño de tabla (solo dentro de una tabla) | Convertir en rango | ✅ Implementada | e2e (escritorio y teléfono): confirmación, colores conservados, referencias a celdas y recargar + pytest (aspecto como formato de las celdas, formato propio encima, filas ocultas, sin estilo, tabla enorme sin estilo, deshacer) |
| Diseño de tabla (solo dentro de una tabla) | Segmentaciones | ✅ Disponible | e2e «slicers»: la segmentación de una columna oculta sus filas y «Borrar filtro» las regresa + `Slicers.test.tsx` + unitaria (comando) + `test_spreadsheet_slicers.py` |
| Diseño de tabla (solo dentro de una tabla) | Fila de encabezado | ✅ Implementada | pytest (mostrar y ocultar, fila libre o desplazar) + unitaria (comando y casilla marcada) |
| Diseño de tabla (solo dentro de una tabla) | Fila de totales | ✅ Implementada | e2e (escritorio y teléfono): «Total» y suma, la lista de funciones con la flecha y Alt+↓, axe en el menú + Vitest (fórmula y función reconocida) + pytest |
| Diseño de tabla (solo dentro de una tabla) | Filas con bandas | ✅ Implementada | e2e (escritorio y teléfono): quitar y deshacer + Vitest (bandas entre las filas que se ven) + pytest |
| Diseño de tabla (solo dentro de una tabla) | Primera columna | ✅ Implementada | Vitest (dibujo de la parte) + pytest + unitaria (comando) |
| Diseño de tabla (solo dentro de una tabla) | Última columna | ✅ Implementada | Vitest (dibujo de la parte) + pytest + unitaria (comando) |
| Diseño de tabla (solo dentro de una tabla) | Columnas con bandas | ✅ Implementada | Vitest (dibujo de la parte) + pytest + unitaria (comando) |
| Diseño de tabla (solo dentro de una tabla) | Botón de filtro | ✅ Implementada | e2e (escritorio y teléfono): la tabla nueva trae botones, filtrar por valores (la fila de totales suma solo lo que se ve, «X de Y registros», recargar), Borrar filtro y ordenar de la tabla, Datos → Filtrar quita los botones y la casilla (desmarcada) los regresa + Vitest (página: lista y criterio con la tabla, Ctrl+Mayús+L; modelo: rango sin la fila de totales, filas filtradas de la hoja y las tablas) + pytest (test_spreadsheet_table_filter.py) |
| Diseño de tabla (solo dentro de una tabla) | Estilos de tabla… | ✅ Implementada | unitaria (comando); abre la galería de «Dar formato como tabla», que tiene e2e |
| Analizar tabla dinámica (dentro de una tabla dinámica) | Nombre de la tabla dinámica… | ✅ Disponible | Vitest (comando) + pytest (`sheet.pivot_name`) |
| Analizar tabla dinámica (dentro de una tabla dinámica) | Opciones… | ✅ Disponible | `PivotDialogs.test.tsx` (nombre, celdas vacías, autoajustar, encabezados) + unitaria (comando) |
| Analizar tabla dinámica (dentro de una tabla dinámica) | Configuración de campo… | ✅ Disponible | `PivotDialogs.test.tsx` (subtotales, orden, agrupar fechas y números con validación) + pytest |
| Analizar tabla dinámica (dentro de una tabla dinámica) | Expandir el campo | ✅ Disponible | unitaria (comando) + pytest (contraídos); el botón «+» de la hoja tiene e2e |
| Analizar tabla dinámica (dentro de una tabla dinámica) | Contraer el campo | ✅ Disponible | unitaria (comando) + pytest; el botón «−» de la hoja tiene e2e |
| Analizar tabla dinámica (dentro de una tabla dinámica) | Actualizar | ✅ Disponible | e2e: el origen cambia y «Actualizar» lo lee (120 y 132) + pytest |
| Analizar tabla dinámica (dentro de una tabla dinámica) | Actualizar todo | ✅ Disponible | unitaria (comando) + pytest (todas las del libro) |
| Analizar tabla dinámica (dentro de una tabla dinámica) | Cambiar origen de datos… | ✅ Disponible | `PivotDialogs.test.tsx` (origen revisado) + pytest |
| Analizar tabla dinámica (dentro de una tabla dinámica) | Borrar campos | ✅ Disponible | unitaria (comando) + pytest (tabla vacía) |
| Analizar tabla dinámica (dentro de una tabla dinámica) | Mover tabla dinámica… | ✅ Disponible | `PivotDialogs.test.tsx` (mover) + pytest |
| Analizar tabla dinámica (dentro de una tabla dinámica) | Eliminar tabla dinámica | ✅ Disponible | e2e: confirmación, celdas vacías y Ctrl+Z + pytest |
| Analizar tabla dinámica (dentro de una tabla dinámica) | Lista de campos | ✅ Disponible | e2e (marcar campos, cerrar y volver a abrir, axe) + `PivotDialogs.test.tsx` (agregar, mover, quitar, solo lectura) |
| Analizar tabla dinámica (dentro de una tabla dinámica) | Encabezados de campo | ✅ Disponible | unitaria (comando y casilla marcada) + pytest |
| Analizar tabla dinámica (dentro de una tabla dinámica) | Gráfico dinámico | ✅ Disponible | unitaria (comando) + pytest + e2e con axe en escritorio y teléfono |
| Analizar tabla dinámica (dentro de una tabla dinámica) | Segmentaciones | ✅ Disponible | e2e «slicers» (escritorio y teléfono, axe en los cuadros) + `Slicers.test.tsx` + unitaria (comando) + `test_spreadsheet_slicers.py` |
| Diseño de tabla dinámica (dentro de una tabla dinámica) | No mostrar subtotales | ✅ Disponible | unitaria (comando y casilla) + pytest |
| Diseño de tabla dinámica (dentro de una tabla dinámica) | Subtotales en la parte inferior del grupo | ✅ Disponible | unitaria (comando y casilla) + pytest (abajo) |
| Diseño de tabla dinámica (dentro de una tabla dinámica) | Subtotales en la parte superior del grupo | ✅ Disponible | unitaria (comando y casilla) + pytest (arriba) |
| Diseño de tabla dinámica (dentro de una tabla dinámica) | Totales generales: desactivados | ✅ Disponible | unitaria (comando y casilla) + pytest |
| Diseño de tabla dinámica (dentro de una tabla dinámica) | Totales generales: filas y columnas | ✅ Disponible | unitaria (comando y casilla) + pytest |
| Diseño de tabla dinámica (dentro de una tabla dinámica) | Totales generales: solo filas | ✅ Disponible | unitaria (comando y casilla) + pytest |
| Diseño de tabla dinámica (dentro de una tabla dinámica) | Totales generales: solo columnas | ✅ Disponible | unitaria (comando y casilla) + pytest |
| Diseño de tabla dinámica (dentro de una tabla dinámica) | Mostrar en forma compacta | ✅ Disponible | e2e (vuelve con Ctrl+Z) + pytest (celda por celda como Excel) |
| Diseño de tabla dinámica (dentro de una tabla dinámica) | Mostrar en forma de esquema | ✅ Disponible | unitaria (comando y casilla) + pytest (celda por celda como Excel) |
| Diseño de tabla dinámica (dentro de una tabla dinámica) | Mostrar en formato tabular | ✅ Disponible | e2e (cada campo en su columna) + pytest (celda por celda como Excel) |
| Diseño de tabla dinámica (dentro de una tabla dinámica) | Estilo claro | ✅ Disponible | unitaria (comando y casilla) + pytest |
| Diseño de tabla dinámica (dentro de una tabla dinámica) | Estilo medio | ✅ Disponible | unitaria (comando y casilla) + pytest |
| Diseño de tabla dinámica (dentro de una tabla dinámica) | Sin estilo | ✅ Disponible | unitaria (comando y casilla) + pytest |
| Formato de forma (con objetos seleccionados) | Formato del objeto | ✅ Disponible | e2e: relleno `#c00000` y texto alternativo + `test_spreadsheet_drawings.py`, `model/drawings.test.ts`, `commands.test.ts`, e2e «drawing objects» |
| Formato de forma (con objetos seleccionados) | Modificar texto | ✅ Disponible | e2e: escribir «Hola» en la forma + Vitest + unitaria (comando) |
| Formato de forma (con objetos seleccionados) | Texto alternativo | ✅ Disponible | e2e (el campo del panel Formato) + pytest (en XLSX) + unitaria (comando) |
| Formato de forma (con objetos seleccionados) | Traer al frente | ✅ Disponible | `model/drawings.test.ts` (orden) + pytest (`objects_order`) + unitaria (comando) |
| Formato de forma (con objetos seleccionados) | Traer adelante | ✅ Disponible | `model/drawings.test.ts` (orden) + pytest + unitaria (comando) |
| Formato de forma (con objetos seleccionados) | Enviar atrás | ✅ Disponible | `model/drawings.test.ts` (orden) + pytest + unitaria (comando) |
| Formato de forma (con objetos seleccionados) | Enviar al fondo | ✅ Disponible | `model/drawings.test.ts` (orden) + pytest + unitaria (comando) |
| Formato de forma (con objetos seleccionados) | Alinear objetos | ✅ Disponible | e2e (alinear arriba) + `model/drawings.test.ts` (las 8 alineaciones) + unitaria (comando) |
| Formato de forma (con objetos seleccionados) | Agrupar objetos | ✅ Disponible | e2e + `model/drawings.test.ts` (miembros juntos en el orden) + pytest (grupos en XLSX) |
| Formato de forma (con objetos seleccionados) | Desagrupar objetos | ✅ Disponible | e2e + `model/drawings.test.ts` + unitaria (comando) |
| Formato de forma (con objetos seleccionados) | Panel de selección | ✅ Disponible | e2e (orden, ocultar y mostrar, axe) + unitaria (comando) |
| Formato de forma (con objetos seleccionados) | Girar 90° a la derecha | ✅ Disponible | `model/drawings.test.ts` (cambiar tamaño girado) + pytest (giro en XLSX) + unitaria (comando) |
| Formato de forma (con objetos seleccionados) | Girar 90° a la izquierda | ✅ Disponible | pytest (giro en XLSX) + unitaria (comando) |
| Formato de forma (con objetos seleccionados) | Voltear verticalmente | ✅ Disponible | pytest (volteo en XLSX) + unitaria (comando) |
| Formato de forma (con objetos seleccionados) | Voltear horizontalmente | ✅ Disponible | pytest (volteo en XLSX) + unitaria (comando) |
| Formato de forma (con objetos seleccionados) | Duplicar | ✅ Disponible | `model/drawings.test.ts` (ids, nombres y grupos nuevos) + unitaria (comando) |
| Formato de forma (con objetos seleccionados) | Eliminar objeto | ✅ Disponible | e2e: eliminar y deshacer + pytest (`objects_delete` y deshacer) + unitaria (comando) |
| Diseño de gráfico (con un gráfico seleccionado) | Cambiar tipo de gráfico | ✅ Disponible | e2e: a línea con marcadores y deshacer + `model/charts.test.ts` (cambiar tipo conserva las series) + unitaria (comando) |
| Diseño de gráfico (con un gráfico seleccionado) | Seleccionar datos | ✅ Disponible | e2e: el rango que creció con la fila insertada + `model/charts.test.ts` (referencias escritas) + pytest (rangos que siguen a la hoja) |
| Diseño de gráfico (con un gráfico seleccionado) | Cambiar entre filas y columnas | ✅ Disponible | e2e: una serie por mes + `model/charts.test.ts` (series por fila) + unitaria (comando) |
| Diseño de gráfico (con un gráfico seleccionado) | Agregar elemento de gráfico | ✅ Disponible | e2e: título y línea de tendencia con ecuación + pytest (tendencias) + unitaria (comando) |
| Diseño de gráfico (con un gráfico seleccionado) | Cambiar colores | ✅ Disponible | `model/charts.test.ts` (paletas de Office) + unitaria (comando); sin prueba de punta a punta |
| Diseño de gráfico (con un gráfico seleccionado) | Guardar como imagen | ✅ Disponible | e2e: PNG «Gráfico 1.png» + unitaria (comando) |
| Segmentación (con una segmentación seleccionada) | Configuración de segmentación… | ✅ Disponible | e2e: título, columnas y estilo oscuro (axe en el cuadro) + `Slicers.test.tsx` (columnas de 1 a 20, cada opción) + pytest (modelo) |
| Segmentación (con una segmentación seleccionada) | Elementos de la segmentación… | ✅ Disponible | e2e: elegir con casillas (axe en el cuadro) + `Slicers.test.tsx` (sin datos, todos = sin filtro, ninguno avisa) + pytest (`slicer_select`) |
| Segmentación (con una segmentación seleccionada) | Borrar filtro | ✅ Disponible | e2e (desde la pestaña y desde el encabezado) + `Slicers.test.tsx` + pytest |
| Segmentación (con una segmentación seleccionada) | Formato del objeto | ✅ Disponible | igual que en «Formato de forma» (mismo comando; para una segmentación, tamaño, posición y texto alternativo) |
| Segmentación (con una segmentación seleccionada) | Texto alternativo | ✅ Disponible | igual que en «Formato de forma» (mismo comando) |
| Segmentación (con una segmentación seleccionada) | Traer al frente | ✅ Disponible | igual que en «Formato de forma» (mismo comando) |
| Segmentación (con una segmentación seleccionada) | Traer adelante | ✅ Disponible | igual que en «Formato de forma» (mismo comando) |
| Segmentación (con una segmentación seleccionada) | Enviar atrás | ✅ Disponible | igual que en «Formato de forma» (mismo comando) |
| Segmentación (con una segmentación seleccionada) | Enviar al fondo | ✅ Disponible | igual que en «Formato de forma» (mismo comando) |
| Segmentación (con una segmentación seleccionada) | Alinear objetos | ✅ Disponible | igual que en «Formato de forma» (mismo comando) |
| Segmentación (con una segmentación seleccionada) | Agrupar objetos | ✅ Disponible | igual que en «Formato de forma» (mismo comando) |
| Segmentación (con una segmentación seleccionada) | Desagrupar objetos | ✅ Disponible | igual que en «Formato de forma» (mismo comando) |
| Segmentación (con una segmentación seleccionada) | Panel de selección | ✅ Disponible | igual que en «Formato de forma» (mismo comando) |
| Segmentación (con una segmentación seleccionada) | Duplicar | ✅ Disponible | igual que en «Formato de forma» (mismo comando) |
| Segmentación (con una segmentación seleccionada) | Eliminar objeto | ✅ Disponible | igual que en «Formato de forma» (mismo comando); eliminar la segmentación de un campo que no está en ninguna área deja de filtrar (pytest) |

### Funciones de cálculo

191 funciones de Excel en el servidor (`backend/app/sheets/calc/functions/`), con nombre en español y en inglés (sin distinguir mayúsculas ni acentos) y ayuda bilingüe (`GET /api/workbooks/functions`). **Cada una tiene al menos un caso en `backend/tests/test_formula_functions.py`** comparado con el resultado documentado de Excel o calculado a mano (errores incluidos). ⚡ = volátil (se recalcula en cada cambio del libro).

Estado: ✅ 187 implementadas y probadas · 🟡 4 parciales · ⏳ 0 · ⛔ 0

| Categoría | N | Funciones (español, inglés entre paréntesis si cambia) | Estado |
|---|---|---|---|
| Matemáticas y trigonometría | 45 | ABS, ACOS, ASENO (ASIN), ATAN, ATAN2, MULTIPLO.SUPERIOR (CEILING), MULTIPLO.SUPERIOR.MAT (CEILING.MATH), COMBINAT (COMBIN), COS, GRADOS (DEGREES), REDONDEA.PAR (EVEN), EXP, FACT, MULTIPLO.INFERIOR (FLOOR), MULTIPLO.INFERIOR.MAT (FLOOR.MATH), M.C.D (GCD), ENTERO (INT), M.C.M (LCM), LN, LOG, LOG10, RESIDUO (MOD), REDOND.MULT (MROUND), REDONDEA.IMPAR (ODD), PI, POTENCIA (POWER), PRODUCTO (PRODUCT), COCIENTE (QUOTIENT), RADIANES (RADIANS), ALEATORIO (RAND) ⚡, ALEATORIO.ENTRE (RANDBETWEEN) ⚡, REDONDEAR (ROUND), REDONDEAR.MENOS (ROUNDDOWN), REDONDEAR.MAS (ROUNDUP), SIGNO (SIGN), SENO (SIN), RAIZ (SQRT), SUBTOTALES (SUBTOTAL) ⚡, SUMA (SUM), SUMAR.SI (SUMIF), SUMAR.SI.CONJUNTO (SUMIFS), SUMAPRODUCTO (SUMPRODUCT), SUMA.CUADRADOS (SUMSQ), TAN, TRUNCAR (TRUNC) | ✅ 45 |
| Estadísticas | 33 | PROMEDIO (AVERAGE), PROMEDIOA (AVERAGEA), PROMEDIO.SI (AVERAGEIF), PROMEDIO.SI.CONJUNTO (AVERAGEIFS), COEF.DE.CORREL (CORREL), CONTAR (COUNT), CONTARA (COUNTA), CONTAR.BLANCO (COUNTBLANK), CONTAR.SI (COUNTIF), CONTAR.SI.CONJUNTO (COUNTIFS), K.ESIMO.MAYOR (LARGE), MAX, MAX.SI.CONJUNTO (MAXIFS), MEDIANA (MEDIAN), MIN, MIN.SI.CONJUNTO (MINIFS), MODA (MODE), MODA.UNO (MODE.SNGL), PERCENTIL (PERCENTILE), PERCENTIL.INC (PERCENTILE.INC), CUARTIL (QUARTILE), CUARTIL.INC (QUARTILE.INC), JERARQUIA (RANK), JERARQUIA.EQV (RANK.EQ), K.ESIMO.MENOR (SMALL), DESVEST (STDEV), DESVEST.P (STDEV.P), DESVEST.M (STDEV.S), DESVESTP (STDEVP), VAR, VAR.P, VAR.S, VARP | ✅ 33 |
| Lógicas | 11 | Y (AND), FALSO (FALSE), SI (IF), SI.ERROR (IFERROR), SI.ND (IFNA), SI.CONJUNTO (IFS), NO (NOT), O (OR), CAMBIAR (SWITCH), VERDADERO (TRUE), XO (XOR) | ✅ 11 |
| Texto | 23 | CARACTER (CHAR), LIMPIAR (CLEAN), CODIGO (CODE), CONCAT, CONCATENAR (CONCATENATE), IGUAL (EXACT), ENCONTRAR (FIND), IZQUIERDA (LEFT), LARGO (LEN), MINUSC (LOWER), EXTRAE (MID), NOMPROPIO (PROPER), REEMPLAZAR (REPLACE), REPETIR (REPT), DERECHA (RIGHT), HALLAR (SEARCH), SUSTITUIR (SUBSTITUTE), T, TEXTO (TEXT), UNIRCADENAS (TEXTJOIN), ESPACIOS (TRIM), MAYUSC (UPPER), VALOR (VALUE) | ✅ 22 · 🟡 1 (TEXT) |
| Fecha y hora | 21 | FECHA (DATE), SIFECHA (DATEDIF), FECHANUMERO (DATEVALUE), DIA (DAY), DIAS (DAYS), FECHA.MES (EDATE), FIN.MES (EOMONTH), HORA (HOUR), ISO.NUM.DE.SEMANA (ISOWEEKNUM), MINUTO (MINUTE), MES (MONTH), DIAS.LAB (NETWORKDAYS), AHORA (NOW) ⚡, SEGUNDO (SECOND), NSHORA (TIME), HORANUMERO (TIMEVALUE), HOY (TODAY) ⚡, DIASEM (WEEKDAY), NUM.DE.SEMANA (WEEKNUM), DIA.LAB (WORKDAY), AÑO (YEAR) | ✅ 21 |
| Búsqueda y referencia | 16 | DIRECCION (ADDRESS), ELEGIR (CHOOSE), COLUMNA (COLUMN), COLUMNAS (COLUMNS), BUSCARH (HLOOKUP), HIPERVINCULO (HYPERLINK), INDICE (INDEX), INDIRECTO (INDIRECT) ⚡, BUSCAR (LOOKUP), COINCIDIR (MATCH), DESREF (OFFSET) ⚡, FILA (ROW), FILAS (ROWS), BUSCARV (VLOOKUP), BUSCARX (XLOOKUP), COINCIDIRX (XMATCH) | ✅ 13 · 🟡 3 (HYPERLINK, INDIRECT, XLOOKUP) |
| Información | 16 | TIPO.DE.ERROR (ERROR.TYPE), ESBLANCO (ISBLANK), ESERR (ISERR), ESERROR (ISERROR), ES.PAR (ISEVEN), ESFORMULA (ISFORMULA), ESLOGICO (ISLOGICAL), ESNOD (ISNA), ESNOTEXTO (ISNONTEXT), ESNUMERO (ISNUMBER), ES.IMPAR (ISODD), ESREF (ISREF), ESTEXTO (ISTEXT), N, NOD (NA), TIPO (TYPE) | ✅ 16 |
| Financieras | 12 | INT.EFECTIVO (EFFECT), VF (FV), PAGOINT (IPMT), TIR (IRR), TASA.NOMINAL (NOMINAL), NPER, VNA (NPV), PAGO (PMT), PAGOPRIN (PPMT), VA (PV), TASA (RATE), SLN | ✅ 12 |
| Bases de datos | 7 | BDPROMEDIO (DAVERAGE), BDCONTAR (DCOUNT), BDCONTARA (DCOUNTA), BDEXTRAER (DGET), BDMAX (DMAX), BDMIN (DMIN), BDSUMA (DSUM) | ✅ 7 |
| Ingeniería | 7 | BIN.A.DEC (BIN2DEC), DEC.A.BIN (DEC2BIN), DEC.A.HEX (DEC2HEX), DEC.A.OCT (DEC2OCT), DELTA, HEX.A.DEC (HEX2DEC), OCT.A.DEC (OCT2DEC) | ✅ 7 |

Parciales:

- **TEXT**: Sin fracciones (`# ?/?`), sin condiciones (`[>100]`) ni horas acumuladas (`[h]`): esas partes del código se ignoran.
- **INDIRECT**: Solo estilo A1 (y referencias a tablas escritas como texto, `INDIRECTO("Tabla1[Monto]")`); con el segundo argumento FALSO (estilo F1C1) devuelve #REF!.
- **XLOOKUP**: Devuelve un valor; devolver una fila o columna completa necesita matrices dinámicas (#VALUE! por ahora).
- **HYPERLINK**: Muestra el texto; la celda todavía no abre la dirección que calcula la fórmula (los hipervínculos de celda sí, ver 2.19).

### Bloqueadas por dependencia externa

| Función | Qué falta |
|---|---|
| Que la IA de la hoja use un modelo (sin él contestan las reglas, y la página lo dice) | Clave de un proveedor de IA configurada en el servidor (REQUIEM ya tiene la integración; sin clave no se llama a ningún modelo) |
| Importar desde Google Sheets a un libro | Cliente OAuth de Google configurado (la integración existe en REQUIEM) |

## 5. Pruebas

| Tipo | Archivo | Qué cubre |
|---|---|---|
| pytest | `backend/tests/test_spreadsheet.py` (19) | Ciclo de vida, papelera, aislamiento entre organizaciones, Observador sin edición; valores tipados y formatos automáticos; deshacer/rehacer exactos; formatos, combinadas y borrado reversibles; insertar/eliminar filas y columnas con deshacer exacto; hojas; ediciones paralelas y conflictos; límites; operaciones inválidas sin cambios; copiar/pegar/valores/formato/transpuesto/mover/rellenar con deshacer exacto; ida y vuelta de valores a texto |
| pytest | `backend/tests/test_formula_parser.py` (26) | Tokens que conservan cada carácter, precedencia de Excel, fórmulas inválidas, referencias a tablas (cada forma de Excel, en español e inglés, y las inválidas), renombrar tablas y columnas y escribirlas como celdas, comillas en nombres de hoja, normalización, desplazamiento al copiar/rellenar, insertar/eliminar filas y columnas, insertar/eliminar celdas (solo se mueve lo que cabe entero en la franja), mover, renombrar y eliminar hojas, reubicar una fórmula cortada |
| pytest | `backend/tests/test_spreadsheet_shift_cells.py` (4) | Insertar celdas hacia abajo y eliminarlas hacia arriba: solo se mueven esas columnas, las fórmulas de la hoja y de otra hoja, una fórmula que también se mueve, un nombre definido, `#REF!` y rangos que se encogen, valores recalculados y deshacer exacto; hacia la derecha y la izquierda; combinaciones, validación, formato condicional y filtro que siguen a las celdas, y partir una combinación o el filtro rechazado sin cambiar nada; la hoja crece lo justo; dirección inválida, fuera de la hoja y edición en paralelo (`409`) |
| pytest | `backend/tests/test_spreadsheet_tables.py` (23) | **Tablas con formato (servidor):** nombres de columna desde los encabezados (vacíos, repetidos, con número o con fórmula) y deshacer y rehacer; crear sin encabezados (inserta la fila desplazando solo esas columnas) o con solo la fila de encabezado; nombres únicos entre tablas y nombres definidos (también al renombrar o cambiar mayúsculas), nombre o estilo inválidos; no encimar con otra tabla, combinadas o el filtro, ni combinar o filtrar dentro; escribir en el encabezado renombra la columna (y deshacer); fila de totales (fórmula por omisión, lo que recuerda al ocultarla, insertar celdas para hacer lugar, libro en inglés con coma decimal); mostrar y ocultar encabezados (fila libre arriba o desplazar); seguir a filas, columnas y celdas insertadas o eliminadas (partirla o dejarla sin datos se rechaza); cortar la tabla completa (en la hoja y a otra) y copiar una parte; duplicar y restaurar hojas y duplicar el libro; estilo, opciones, cambiar tamaño, convertir en rango, tabla inexistente y `table_restore` inválido; **convertir en rango conserva el aspecto** (Estilo medio 2 celda por celda: encabezado, bandas y líneas; el formato propio encima; deshacer exacto; sin estilo no cambia nada; Estilo claro 1 con una fila oculta: las bandas siguen a las filas que se ven) y una tabla enorme se convierte sin su estilo con aviso. **Referencias a tablas:** columna calculada con `[@Cantidad]*[@Monto]`, mayúsculas de la tabla, la tabla que crece al insertar una fila y su fila de totales, con deshacer; renombrar la tabla o una columna cambia las fórmulas y los nombres definidos (y deshacer); convertir en rango las escribe como celdas; copiar fuera de la tabla las califica (también a otra hoja y fuera de las filas de datos); duplicar la hoja apunta a la tabla copiada; una fórmula escrita antes de la tabla; SUBTOTALES con filtro y filas ocultas a mano; reglas que rechazan referencias a tablas (INDIRECTO sí) y «Rastrear precedentes»; descargar en ODS y XML de Excel 2003 (sin tablas) con las referencias como celdas, también en los nombres, y mismos resultados al volver |
| pytest | `backend/tests/test_spreadsheet_table_files.py` (9) | **Tablas en archivos:** un XLSX como lo deja Excel («esta fila» guardada como `Tabla[[#This Row],[Col]]` se escribe `[@Col]` dentro y `Ventas[@Precio]` fuera; `#Totals`; estilo, primera columna, bandas y botón de filtro; fila de totales con rótulo y suma; tabla sin encabezados con la fila de totales oculta que recuerda su promedio; encabezado con número como texto fijo; estilo propio del libro avisado y el filtro de la tabla con su criterio, la fila que oculta como suya y la oculta a mano aparte; mismos resultados que el archivo); tablas que no se pueden guardar (encimadas, con menos columnas que su rango, con celdas combinadas) quedan como celdas con aviso y #REF!; al importar como hojas nuevas un nombre repetido se renombra y las fórmulas lo siguen (con deshacer); en la celda seleccionada las referencias se escriben como celdas; el XLSX que guarda LibreOffice de una tabla vuelve como tabla (sin estilo) con sus fórmulas. **Descargar en
XLSX:** dos tablas (con estilo, primera columna, columna calculada, fila de totales con rótulo, máximo, fórmula propia y
suma; y otra sin encabezados ni estilo con su promedio recordado) leídas con openpyxl (rango, `headerRowCount`,
totales, estilo y opciones, autofiltro sin la fila de totales, columnas, referencias en la forma del archivo y el
nombre definido, tema de Office 2013) y de vuelta en REQUIEM con las mismas tablas y resultados; LibreOffice calcula
el archivo con su motor (mismos resultados) y su XLSX vuelve con la tabla. **Formatos sin tablas:** ODS y XML de
Excel 2003 vuelven a REQUIEM con el aspecto del Estilo medio 2 en las celdas (encabezado, bandas, primera columna,
líneas) y el formato propio encima, sin tablas ni filtro y con los mismos resultados; una tabla sin estilo no cambia;
el rango de base de datos del ODS (sin la fila de totales); el HTML con los colores; el límite de celdas con aspecto;
**LibreOffice** abre el ODS con el aspecto y al guardarlo como XLSX escribe la tabla, que REQUIEM vuelve a leer |
| pytest | `backend/tests/test_spreadsheet_table_filter.py` (10) | **El filtro de cada tabla:** filtrar una columna, sumar otra, editar y volver a aplicar, con deshacer, rehacer y el historial como «Filtro»; la lista «Por valores» de la tabla, columna fuera de la tabla, tabla inexistente, tabla sin botones y un filtro fuera de la tabla rechazados; quitar el botón de filtro muestra las filas y deshacer las vuelve a ocultar; SUBTOTALES en la fila de totales, con códigos 9 y 109 y con `Tabla1[Precio]` (300 contra 680 de SUMA); quitar la fila de encabezado o convertir en rango quita el filtro y las bandas siguen a lo que se ve; ordenar deja las filas filtradas en su lugar y borrar o dar formato solo cambia lo visible; insertar y eliminar filas y columnas (vuelve a filtrar sin la columna eliminada), eliminar la fila de encabezado, «Mostrar filas» y cortar la tabla a otro lugar; duplicar la hoja; XLSX de ida y vuelta (criterios por valores y por condición, filas ocultas del filtro y a mano por separado); **LibreOffice** abre el filtro de la tabla, calcula SUBTOTALES(109) igual y lo vuelve a guardar igual; ODS con las filas ocultas a mano |
| pytest | `backend/tests/test_spreadsheet_text_layout.py` (14) | Subíndice, superíndice, girado, vertical y reducir hasta ajustar como formato de la celda: girado y vertical se quitan uno al otro, 0° es sin girar, deshacer, y valores fuera de rango o inventados rechazados sin cambios; los códigos `textRotation` de Excel en ambos sentidos (8 casos); XLSX exportado (lo que encuentra Excel) y reimportado igual; un XLSX como los de Excel con texto hacia abajo, vertical, sub/superíndice y reducir; ODS, XML de Excel 2003 y HTML exportados y reimportados igual; un ODS con texto de cabeza (180°) que se avisa y ángulos en radianes; **LibreOffice** abre nuestro XLSX y nuestro ODS y REQUIEM lee lo que guarda (también como `.xls`) |
| pytest | `backend/tests/test_formula_functions.py` (408) | 383 casos (fórmula → resultado de Excel): operadores, conversiones y **al menos un caso por cada una de las 191 funciones**, en inglés y en español; coma decimal; booleanos en inglés y zona horaria; SUBTOTALES con filas ocultas por un filtro o a mano y con otros SUBTOTALES; referencias a tablas (cada forma, dentro y fuera de la tabla, en la fila de totales, con INDIRECTO y con un filtro) |
| pytest | `backend/tests/test_spreadsheet_formulas.py` (7) | Cadenas entre hojas, ciclos, un lote que actualiza todo; insertar/eliminar filas y columnas ajusta fórmulas en todas las hojas y se deshace exacto; renombrar y eliminar hojas; rellenar, cortar y pegar con referencias; volátiles, modo manual, recálculo y libros duplicados; límite de recálculo que rechaza el lote entero; catálogo, precedentes/dependientes y celdas con error |
| pytest | `backend/tests/test_spreadsheet_files.py` (20) | **Nombres:** del libro y de hoja con comentario hacia XLSX y ODS y de vuelta; LibreOffice los calcula igual y los conserva; un ODS de LibreOffice con nombres se importa; ocultos e internos de Excel. **ODS:** OpenFormula y formatos numéricos en ambos sentidos, exportar y reimportar idéntico (formatos, combinadas, tamaños, ocultas, inmovilizado, color de pestaña), LibreOffice en ambos sentidos con los 359 casos de funciones, macros de Basic, archivo cifrado y un millón de filas repetidas sin expandir. **XLSX/CSV/TSV:** traducción de fórmulas y nombres de hoja; archivos manipulados (nombres de hoja repetidos o largos, combinadas encimadas); importar XLSX con valores, fechas, fórmulas, formatos, colores del tema, combinadas, tamaños, ocultas, inmovilizado y todo lo que no se importa en el informe; XLSM sin macros; archivos rechazados sin dejar nada a medias; límite del plan y permisos; exportar XLSX (fórmulas, resultados guardados, formatos) y reimportarlo idéntico; resultado alterado en el archivo detectado; CSV/TSV (coma decimal, Windows-1252, protección contra inyección); límites; **LibreOffice** abre y recalcula igual, y los casos de funciones coinciden salvo diferencias documentadas |
| pytest | `backend/tests/test_spreadsheet_names.py` (6) | Nombres en el evaluador (rangos, constantes, anidados, ciclos, ámbito); crear, cambiar, renombrar (también en las fórmulas) y eliminar con deshacer/rehacer exactos y recálculo de quien los usa; reglas y errores (inválido, ocupado, inexistente, lote rechazado completo); el nombre de la hoja gana al del libro; insertar/eliminar filas, renombrar y eliminar hojas, cortar y pegar con deshacer; duplicar libro; precedentes a través de un nombre |
| pytest | `backend/tests/test_spreadsheet_formats.py` (25) | **Importar datos al libro abierto:** como hojas nuevas (después de la actual, nombres únicos que las fórmulas siguen, nombres definidos que chocan se avisan, deshacer y rehacer completos, historial, plan) y en la celda seleccionada (como pegar, con lo que ya leía esas celdas recalculado y deshacer exacto); libro con coma decimal; permisos, hoja inexistente, fuera de la hoja, modo inválido, edición en paralelo (se vuelve a leer todo) y límite del plan. **Formatos:** | Notación F1C1 en ambos sentidos (10 casos y referencias fuera de la hoja); JSON con tipos y TXT; **SQL ejecutado en SQLite y en PostgreSQL** (tipos por columna, comillas y punto y coma en el texto, errores como NULL); HTML escapado (un `<script>` escrito en una celda queda como texto) con formato, combinadas y tamaños; XML de Excel 2003 exportado y reimportado igual, con nombres, y **LibreOffice lo abre y calcula igual**; XML 2003 de otro sistema (estilos con herencia, formatos con nombre, fechas, lógicos, errores, combinadas, columnas repetidas, hoja oculta, inmovilizado, nombres) también como `.xls`; página web con tablas (colspan/rowspan, `<th>`, estilos en línea, script ignorado, tabla anidada, una fórmula que llega como texto) también como `.xls`; texto separado por tabuladores como `.xls`; `.xls` dañado; **`.xls` de Excel 97-2003 escrito por LibreOffice** (valores, fechas, formatos, bordes, combinadas, ocultas, nombres); permisos y límites |
| pytest | `backend/tests/test_spreadsheet_page.py` (4) | Configuración de página como operación con deshacer e historial; errores (área fuera de la hoja, márgenes sin espacio, valores inválidos, Observador); insertar/eliminar filas y columnas mueve área, títulos y saltos con deshacer exacto; duplicar copia la configuración; ida y vuelta por XLSX y **LibreOffice la conserva** |
| pytest | `backend/tests/test_spreadsheet_find.py` (18) | Comodines como Excel (11 casos), mayúsculas, toda la celda, reemplazos con `*` que toma todo lo posible, patrones que no se vuelven lentos con 32,767 caracteres; buscar en fórmulas y en valores con su formato, por filas y por columnas, en la selección, el apóstrofo que no cuenta, errores, aislamiento entre organizaciones y Observador (busca, no reemplaza); en el libro sin hojas ocultas; reemplazar todos con deshacer y rehacer exactos, fórmula que se recalcula, número que se vuelve a interpretar, apóstrofo conservado, fórmula que no se rompe (se salta y se avisa), toda la celda, solo una celda, en todo el libro, sin coincidencias sin cambio de revisión ni historial |
| pytest | `backend/tests/test_spreadsheet_sort.py` (19) | Orden de texto como Excel (acentos y mayúsculas como desempate, apóstrofo y guion, ñ en español), valores de A a Z y de Z a A con las vacías al final, listas personalizadas; ordenar con encabezado y deshacer/rehacer exactos e historial; varios niveles con fechas; ya ordenado no cambia nada; por color de celda y de fuente; distinguir mayúsculas; de izquierda a derecha; una fórmula en `#REF!` que vuelve exacta al deshacer; filas ocultas en su lugar y columnas completas recortadas; 12,000 filas (la respuesta pide volver a leer); errores (nivel fuera del rango o repetido, encabezado de izquierda a derecha, combinadas, permutación inválida); Observador y otra organización; región actual (diagonales, sin ampliar, vacía), títulos, tipos y colores; reglas de encabezado |
| pytest | `backend/tests/test_spreadsheet_filter.py` (41) | Activar con una celda (toma el bloque) o con los títulos, quitar y deshacer; por valores (sin mayúsculas, vacías) y la lista de cada columna (cuántas veces, tipo, colores, solo lo que pasan las otras columnas, máximo de valores y de caracteres); 18 condiciones de texto, número y fecha (comodines, entre, Y/O, vacías, números y fechas escritos como en la celda); 10 mejores y por ciento con empates, promedio, color de relleno y de fuente, periodos respecto a hoy (con una fecha fija); varias columnas, volver a aplicar y el rango que crece, borrar criterios; filas ocultas a mano aparte y «Mostrar filas»; ordenar con filtro (las ocultas en su lugar); insertar y eliminar filas y columnas (y perder los títulos); borrar y dar formato solo a lo visible; duplicar hoja y libro; validación (columna fuera, rango vacío o demasiado grande, criterios inválidos); Observador y otra organización |
| pytest | `backend/tests/test_spreadsheet_filter_files.py` (7) | Filtro en XLSX: un archivo como lo guarda Excel (rango, valores y condición) con filas ocultas que no eran del filtro y una vista sin volver a aplicar; cada clase de criterio de Excel traducida (comodines de texto, «vacías», 10 inferiores por ciento, promedio, mes de cualquier año, fecha como número de serie → ISO, color de relleno y de fuente, fechas agrupadas por mes y día, ícono con aviso); exportar y revisar lo que encuentra Excel (rango, criterios, número de serie, filas ocultas), volver a importar igual y **LibreOffice** abre el filtro y lo vuelve a guardar igual; importar al libro abierto como hojas nuevas (con deshacer y rehacer) y en una celda (sin filtro, con aviso). Filtro en ODS: suma de productos de LibreOffice → un criterio por columna, filas filtradas aparte de las ocultas a mano y fuera del rango; avisos para expresión regular, «o» entre columnas, un segundo filtro y uno sin botones; exportar como LibreOffice (la «o» repartida, valores, «no vacías», fechas como número de serie, `<` escapado, comodines declarados, «filter» y «collapse»), volver a importar igual, promedio sin escribir con sus filas filtradas; **LibreOffice** vuelve a guardar el filtro igual y su ODS hecho desde un XLSX se entiende (texto, 10 inferiores, color, fechas en ISO) |
| pytest | `backend/tests/test_spreadsheet_advanced_filter.py` (9) | **Filtro avanzado:** «y» en una fila y «o» entre filas con deshacer e historial; sin botones (no acepta criterios por columna) y «Filtrar» lo reemplaza; comienza con, exacto (`="=x"`), una fórmula con error, `<>`, comodines, números, dos condiciones de la misma columna, títulos sin mayúsculas, `=` y `<>` solos y la fila vacía; criterios calculados y los errores de título y de fórmula; traslape; solo únicos y sin criterios; volver a aplicar (crece sin tragarse los criterios), insertar filas que los mueven, eliminar su fila de títulos (ya no se puede volver a aplicar), deshacer y borrar; criterios en otra hoja que la siguen y se pierden si se elimina; copiar todas las columnas con valores y formato (historial «Celdas»), columnas elegidas, únicos, destino con datos, reemplazar, título desconocido, destino chico y traslapes; copiar desde otra hoja |
| pytest | `backend/tests/test_spreadsheet_advanced_filter_files.py` (6) | **Filtro avanzado en archivos:** XLSX como Excel (modo filtro sin `<autoFilter>`, `_xlnm._FilterDatabase` y `_xlnm.Criteria` de la hoja, filas ocultas) que vuelve igual y se puede volver a aplicar; LibreOffice lo vuelve a guardar con los mismos nombres; criterios en otra hoja (también al importar como hojas nuevas); un XLSX de Excel con ocultas a mano fuera de la lista y criterios `#REF!` (sin criterios, con aviso); ODS como LibreOffice (sin botones, rango de criterios, sin repetidos, condiciones traducidas) que vuelve igual, LibreOffice lo abre como su filtro avanzado y lo guarda en ODS y XLSX; criterios calculados en otra hoja; «copiar a» de LibreOffice no deja filtrada la lista |
| pytest | `backend/tests/test_spreadsheet_evaluate.py` (5) | **Evaluar fórmula:** los pasos como Excel (referencias, rangos que se quedan escritos, argumentos de referencia, SI/SI.ERROR/ELEGIR solo con su rama, SI.CONJUNTO y CAMBIAR, paréntesis anidados, negativos con paréntesis), entrar a la fórmula de una celda, un nombre, una tabla y otra hoja; coma decimal, ALEATORIO, una fórmula inválida y errores; más de 500 pasos con el resultado completo; solo lectura y aislamiento entre organizaciones |
| pytest | `backend/tests/test_spreadsheet_watches.py` (5) | **Ventana de inspección:** el módulo (sin repetidos, límites, mover con filas y columnas); valores, fórmulas y nombres de las celdas de todo el libro, insertar y eliminar filas y columnas, deshacer e historial «Inspección»; más de 500 y fuera de la hoja rechazados, el Observador no puede; XLSX de ida y vuelta y la hoja duplicada; un archivo de Excel con `cellWatches` |
| pytest | `backend/tests/test_spreadsheet_drawings.py` (13) | **Objetos de dibujo:** el módulo (límites, líneas sin relleno ni texto, moverse con filas y columnas, desaparecer con su fila); el catálogo de íconos igual al de la hoja; imágenes revisadas, guardadas sin metadatos y una sola vez, formatos y tamaños rechazados, límite por libro, otra organización no las ve y un Observador las ve pero no sube; `objects_put`, `objects_delete` y `objects_order` con deshacer y rehacer, mover al insertar filas; errores y límites; imagen en una celda (estilo `im`); XLSX ida y vuelta (imagen con borde, cuadro de texto con fuente, forma girada y oculta, flecha volteada, grupo) con las posiciones; íconos como imagen e imágenes que faltan; un dibujo como lo deja Excel (las tres anclas, colores del tema y de estilo, grupos anidados, partes no compatibles en el informe); los objetos no entran a una celda al importar; **LibreOffice** abre el XLSX con sus objetos y su ODS vuelve con la imagen; ODS ida y vuelta y LibreOffice lee nuestro ODS |
| pytest | `backend/tests/test_spreadsheet_outline.py` (7) | **Esquema:** agrupar y desagrupar filas y columnas (niveles anidados, más de 7 rechazado, desagrupar sin grupo), el «−»/«+» oculta y muestra (sin abrir un grupo de adentro que estaba contraído), los botones de nivel, borrar el esquema, la configuración de los resúmenes, insertar y eliminar filas dentro y fuera de un grupo, duplicar la hoja, historial «Esquema» y deshacer exacto; el Observador no puede |
| pytest | `backend/tests/test_spreadsheet_subtotals.py` (4) | **Subtotales:** rótulos y niveles como Excel; agregar con una fórmula que sigue a la lista, los resultados, `=SUBTOTALES(9,C2:C3)` con su rótulo en negrita, el total general, los niveles, la respuesta con los grupos y la lista nueva, el nivel 2, deshacer, promedio con saltos de página y «Quitar todos»; reemplazar, anidar sin reemplazar, resumen arriba, en inglés y los errores (tabla, columnas, sin subtotales, demasiados grupos); `rows_many` igual a insertar y eliminar fila por fila (esquema, nombres, fórmulas de otra hoja) y su deshacer |
| pytest | `backend/tests/test_spreadsheet_outline_files.py` (8) | **Esquema en archivos:** XLSX como Excel y de vuelta, resúmenes arriba y a la izquierda, más de 7 niveles con aviso, ODS como LibreOffice y de vuelta; **LibreOffice** convierte XLSX→ODS, ODS→XLSX y XLSX→XLS y el esquema vuelve; subtotales en XLSX como `=SUBTOTAL(9,C2:C3)` con sus niveles |
| pytest | `backend/tests/test_spreadsheet_links.py` (19) | **Hipervínculos:** insertar una página con su texto e información en pantalla (aspecto de Excel, recálculo de quien lee la celda, historial «Hipervínculo», deshacer exacto), el texto siempre literal, quitarlo deja los demás formatos; lugares del libro y nombres, varios rangos, un texto para un rango rechazado; direcciones como Excel pero solo seguras (`www`, correos, `tel:`, `ftp:`; `javascript:`, `vbscript:`, archivos, rutas de red y caracteres de control rechazados, también por un cambio de formato); el vínculo viaja al ordenar, insertar y copiar, pegar formatos no lo lleva, borrar formatos y contenido lo conservan y borrar todo lo quita; solo las filas visibles de un filtro; el Observador no puede |
| pytest | `backend/tests/test_spreadsheet_links_files.py` (8) | **Hipervínculos en archivos:** XLSX ida y vuelta (dirección, lugar `'Mi hoja'!B3:C4`, correo con asunto, número, nombre definido, información en pantalla, color y subrayado); un XLSX como los de Excel con vínculos a archivos y programas (quedan como texto, aviso con 3) y dirección con lugar; ODS ida y vuelta con `text:a`; XML de Excel 2003 y HTML; una página web con vínculos relativos y `javascript:` ignorados; **LibreOffice** convierte XLSX→ODS, ODS→XLSX y XLSX→XLS y REQUIEM vuelve a leer los vínculos |
| pytest | `backend/tests/test_spreadsheet_cell_styles.py` (51) | **Estilos de celda:** los 47 del catálogo con sus partes, grupos y `builtinId` únicos; aplicar cambia solo las partes del estilo (Bueno conserva el formato de número; Millares y Porcentaje solo el número; Título 1 la fuente y el borde de abajo), lo que el estilo no dice vuelve a lo predeterminado, «Normal» deja la celda sin formato; la celda recuerda su estilo y otro formato encima lo conserva; varios rangos y solo las filas visibles de un filtro, deshacer exacto e historial «Formato»; nombre desconocido y `cn` inválido (también «Normal») rechazados sin cambios; el Observador no puede; los tres cambios de Excel 2013+ y los datos de la hoja (TypeScript) iguales a los del servidor |
| pytest | `backend/tests/test_spreadsheet_cell_styles_files.py` (8) | **Estilos de celda en archivos:** XLSX con un estilo con nombre y su `builtinId` por cada estilo usado, ida y vuelta igual; un XLSX como los de Excel (nombres traducidos y en otro orden, un estilo propio que llega con su formato y un aviso, «Hipervínculo» ignorado); ODS con estilos comunes «Excel Built-in» y lo que la celda quitó escrito como «sin», ida y vuelta igual; **LibreOffice** convierte XLSX→ODS, XLSX→XLSX, ODS→XLSX y ODS→ODS y REQUIEM vuelve a leer el mismo estilo, colores, bordes y formatos |
| pytest | `backend/tests/test_spreadsheet_validation.py` (24) | Entero que revisa lo escrito y no lo pegado; advertencia e información que esperan el «sí» de la persona; listas escritas o tomadas de celdas (sin mayúsculas, lo que se ve con su formato, vacíos de en medio, una fila sirve y un bloque no) y la lista desplegable que siempre escribe un valor de la lista; fechas, horas, longitud, límites desde celdas y fórmulas personalizadas; fórmulas escritas desde la celda activa y reglas iguales que se juntan; una regla nueva toma sus celdas de la anterior y «Borrar todos» con deshacer; insertar y eliminar filas y columnas; copiar, rellenar y cortar como Excel; «Borrar todo» quita la regla (con filtro, solo en lo visible) y borrar contenido no; renombrar, eliminar y copiar hojas y libros; topes de los círculos; 9 reglas que Excel no aceptaría; límites y lo que limpia el cuadro; Observador y otra organización; geometría de rangos |
| pytest | `backend/tests/test_spreadsheet_validation_files.py` (9) | Un XLSX como los de Excel con una regla de cada tipo (mensajes, «showDropDown» al revés, fechas y horas como se escriben, rangos en el orden del archivo, un límite que va como fórmula, la lista de Excel 2010+ que lee otra hoja en la extensión x14, una regla que lee otro libro con aviso) que después funciona como las del cuadro; sistema de fechas 1904; exportar a XLSX y a ODS (lo que encuentra Excel o LibreOffice: tipo, operador, fórmulas desde el primer rango, mensajes, una columna completa sin escribir un millón de filas) y volver a importar igual; **LibreOffice** guarda nuestras reglas en ODS y en XLSX y REQUIEM las lee igual; libro con coma decimal (lo que no cabe en XLSX se omite y en ODS se guarda); importar al libro abierto como hojas nuevas (la lista sigue a su hoja renombrada, coma decimal) y en una celda (con aviso); mensajes recortados; ODS de otros programas (lista ordenada, macro, límites con «;», condición sin tipo, celdas combinadas, condición desconocida y regla sin definir con aviso) |
| pytest | `backend/tests/test_spreadsheet_cond_format.py` (32) | Valor de la celda como Excel (texto mayor que un número, vacía como 0, límites al revés, textos sin mayúsculas); prioridad, formatos que se suman y «Detener si es verdad»; texto con comodines de HALLAR; fechas (los 10 periodos con una fecha fija), vacías y errores; fórmulas desde la celda activa; superiores e inferiores, promedio y desviaciones; duplicados y únicos; escalas, barras e iconos; insertar y eliminar filas y columnas, renombrar y eliminar hojas; pegar, rellenar y cortar; administrar (editar, mover, eliminar y borrar) con deshacer exacto; reglas incompletas rechazadas por campo; límites, permisos, Observador, otra organización y copias de hojas y libros |
| pytest | `backend/tests/test_spreadsheet_cond_format_files.py` (8) | Un XLSX como los de Excel 365 con una regla de cada tipo (formatos diferenciales con «sin cursiva», tachado, subrayado doble, borde y formato de número; barra completada por la extensión x14; estrellas y una regla que lee otra hoja solo en x14; «Comienza con» una celda; comillas dentro del texto; dos rangos en el orden del archivo) que después se aplica, y los avisos de iconos mezclados, tabla dinámica y otro libro; exportar a XLSX y a ODS (lo que encuentran Excel y LibreOffice: prioridad, «Detener si es verdad», fórmulas desde el primer rango, x14, estilos con nombre, iconos al revés) y volver a importar igual (en ODS, con lo que LibreOffice no tiene); un ODS con solo condiciones de ODF 1.2; las comillas que LibreOffice no duplica y una entrada desconocida; **LibreOffice** guarda nuestras reglas en ODS y en XLSX y REQUIEM las lee (con lo que LibreOffice pierde, comprobado regla por regla); libro con coma decimal; importar al libro abierto como hojas nuevas (la fórmula sigue a su hoja renombrada) y en una celda (con aviso) |
| pytest | `backend/tests/test_spreadsheet_charts.py` (9) | **Gráficos:** el modelo (tipos, combinados solo en columnas, líneas y áreas, rangos de una sola fila o columna, límites de los ejes, logarítmica sin cero, tipos inventados rechazados, los tipos de una serie conservan las demás); valores, categorías, formatos, nombres escritos y filas ocultas; dispersión y burbujas (X numérica o 1, 2, 3…); histograma (regla de Scott con tres cifras, ancho, número, desbordamiento), Pareto y cascada; las 6 líneas de tendencia con ecuación y R²; los datos calculados por la API y la vista previa (con su error 422); los rangos siguen a filas, columnas, hojas renombradas, eliminadas y duplicadas y a cortar y pegar, con deshacer exacto; otra organización no los ve y el Observador no los cambia; un libro con gráficos se descarga en XLSX, ODS, XML, HTML y CSV |
| pytest | `backend/tests/test_spreadsheet_chart_files.py` (8) | **Gráficos en XLSX:** los 13 tipos de REQUIEM (y un combinado con eje secundario) van a XLSX con sus rangos y vuelven igual (series, colores, marcadores, tendencias, ejes, leyenda, títulos, fondos, intervalos y totales; los calculados por su extensión); los gráficos de Excel hechos con openpyxl (combinado con eje secundario, circular con título automático, dispersión de solo marcadores, 3D que queda en 2D, cotizaciones en el informe) con sus valores leídos de las celdas; los de Office 2016 (cascada con totales, embudo, histograma con intervalos; rectángulos en el informe); **LibreOffice** abre los gráficos y REQUIEM lee los que él guarda en XLSX; los gráficos siguen a una hoja renombrada al importar |
| pytest | `backend/tests/test_spreadsheet_pivots.py` (15) | **Tablas dinámicas:** el modelo (áreas, «Σ Valores», origen, mover y cortar); el diseño compacto, de esquema y tabular comparado celda por celda con el de Excel (encabezados, subtotales arriba y abajo, total general, «(en blanco)», mayúsculas, ocultos, contraídos, sin subtotales, orden por etiqueta y por valor, área Filtros, solo valores, tabla vacía); las 11 funciones contra cálculos a mano, con textos y errores en el origen; «Mostrar valores como» (% del total, de la columna, de la fila, del total principal, acumulado, % acumulado y clasificación); agrupar fechas (años, trimestres, meses) y números en intervalos; inglés; campos que ya no están. Por la API: crear, actualizar, cambiar campos (las celdas que ya no ocupa se borran), eliminar y deshacer cada paso; celdas protegidas (escribir, borrar una parte, combinar, tabla encima, insertar filas en medio) y formato permitido; borrar toda la tabla dinámica la elimina; destino con datos (preguntar y deshacer devuelve lo que había), encima del origen, campo o hoja que no existe, título vacío; revisar un origen; se mueve con las filas; el origen sigue a las filas, a la hoja renombrada o eliminada y a una tabla (crece, cambia de nombre, se convierte en rango); elementos de un campo para su filtro; en una hoja nueva en el mismo lote (deshacer quita las dos) y «new» sin hoja nueva rechazado |
| pytest | `backend/tests/test_spreadsheet_pivot_files.py` (4) | **Tablas dinámicas en XLSX:** dos tablas dinámicas (fechas agrupadas en años y meses en columnas con dos campos de valores, tabular, de la Z a la A, un elemento oculto y otro contraído; y otra sobre una tabla con un filtro de un elemento, números en intervalos, «% del total general» con formato, «Total en», orden por un valor, esquema con subtotales abajo, sin totales generales ni encabezados y texto en vacías) van a XLSX (cachés con registros y `refreshOnLoad`, origen por rango y por tabla, «Mostrar valores como», `pageField` con su elemento) y vuelven iguales, con las mismas celdas; openpyxl las reconoce; **LibreOffice** las abre como tablas dinámicas (pilotos de datos en ODS), da los mismos números, y REQUIEM lee la que él guarda; los pilotos de datos de ODS quedan con sus valores y aviso; «Diferencia de», un campo calculado, un filtro de etiqueta y una definición dañada quedan con los valores del archivo y aviso (sin impedir importar el libro); el orden manual (de la Z a la A, u otro con aviso); importar al libro abierto con la hoja renombrada (su origen la sigue) y en la celda seleccionada (solo valores, con aviso) |
| pytest | `backend/tests/test_spreadsheet_slicers.py` (5) | **Segmentaciones (servidor):** el modelo (un solo destino, estilos); el motor (un campo sin área filtra solo con segmentación; botones elegidos y sin datos con los otros filtros; orden Z→A con la etiqueta como se escribió; campo agrupado o inexistente); en una tabla dinámica elegir filtra y se deshace, elegir lo mismo no cambia nada, «Borrar filtro», ninguno o desconocidos se rechazan, un campo en filas usa su filtro, quitar la segmentación libera lo oculto y deshacer lo devuelve, agregarla lo vuelve a aplicar, eliminar la tabla dinámica se las lleva; duplicar la hoja; campo o tabla dinámica que ya no están; en una tabla, elegir pone «Filtrar por valores» (sin mayúsculas, vacías), con datos según los otros filtros, todos = sin criterio, sigue al renombrar la tabla y la columna, sin botones de filtro no se puede elegir, duplicar la hoja, convertir en rango se las lleva (y deshacer las devuelve); ODS no las escribe |
| pytest | `backend/tests/test_spreadsheet_slicer_files.py` (4) | **Segmentaciones en XLSX:** las partes como las guarda Excel (cachés con sus nombres definidos `Slicer_…`, partes `slicers` en sus hojas, listas del libro y de las hojas, tipos de contenido, marcos del dibujo con su respaldo; en la caché de la tabla dinámica, cada elemento con su lugar, elegido o sin datos, y en la tabla dinámica el número de su caché y el filtro de un campo sin área; en la de una tabla, su número y columna); openpyxl lo abre; ida y vuelta en REQUIEM (sin avisos, sin los nombres de las cachés, mismos títulos, columnas, estilos, orden, encabezado, lugar, lo elegido y las mismas celdas de la tabla dinámica); LibreOffice lo abre (los rectángulos de respaldo y la tabla dinámica) y su XLSX se importa; sin su tabla dinámica o sin su caché no se importa y se informa; la de un campo agrupado en intervalos no se escribe; al importar hojas a un libro abierto sigue a su tabla renombrada y a su tabla dinámica |
| pytest | `backend/tests/test_spreadsheet_special.py` (12) | **Ir a especial (servidor):** juntar celdas en áreas (tramos, rectángulos encimados, intersección); celdas en blanco, constantes y fórmulas por tipo (en el rango usado o en lo elegido, también con varias áreas); región actual, última celda y solo celdas visibles (sin filas ni columnas ocultas ni las que oculta el filtro); diferencias entre filas y columnas (fórmulas comparadas como al copiarlas, textos sin distinguir mayúsculas); precedentes y dependientes directos y de todos los niveles en la misma hoja; celdas con formato condicional o validación (todas o las de las reglas de la celda activa); demasiadas áreas se rechazan (no se entrega una parte); datos inválidos, hoja de otro libro y otra organización rechazados; borrar varias áreas con un solo deshacer; Ctrl+Enter en todas las celdas elegidas (fórmulas movidas, sin las celdas tapadas por combinaciones ni las filas filtradas, con el límite del lote); formato y estilo de celda en 45 áreas separadas con un solo deshacer (más de 2,000 áreas se rechazan) |
| Vitest | `model/banding.test.ts` (2) | **Colores alternos:** reglas por paridad de fila con el color 1 en la primera fila de datos, encabezado y pie encima (en negrita, con texto legible); el separador del libro (`;` con coma decimal); reemplaza solo las reglas de colores alternos del rango; un rango sin filas de datos no se acepta |
| Playwright | `frontend/e2e/spreadsheet.spec.ts` (escritorio y Pixel 7) | **Colores alternos:** con una celda propone la región A1:B5 con encabezado; pie y «Estilo 2» (axe en el cuadro); colores del encabezado, filas y pie; siguen al recargar; «Quitar colores alternos» y Ctrl+Z |
| pytest | `backend/tests/test_spreadsheet_accessibility.py` (3) | **Comprobar accesibilidad:** un libro limpio solo sugiere cambiar el nombre de la hoja (y nada después de cambiarlo); imagen sin texto alternativo (la forma con texto no cuenta), imagen en celda sin él y tabla sin encabezado como errores, primero; contraste (gris claro sobre blanco sí, negro sobre amarillo no, texto grande con 3 a 1), celdas combinadas y vínculo con la dirección como advertencias; cuántos hay de cada clase; otra organización → 404 |
| Playwright | `frontend/e2e/spreadsheet.spec.ts` (escritorio y Pixel 7) | **Comprobar accesibilidad:** celdas combinadas y nombre predeterminado (axe en el cuadro), «Ir» a las combinadas, separarlas y volver a comprobar, cambiar el nombre de la hoja y ya no hay nada |
| pytest | `backend/tests/test_spreadsheet_checkbox.py` (2) | **Casillas e imagen en celda:** casillas como formato con FALSO en las vacías; marcar con VERDADERO y contarlas con CONTAR.SI; quitarla deja el valor; deshacer quita casillas y valores juntos; valores inválidos rechazados; imagen en celda con su texto alternativo (un identificador que no es imagen se rechaza); en XLSX, la casilla como VERDADERO |
| Vitest | `SymbolDialog.test.tsx` (2) | **Símbolo:** búsqueda sin acentos, en inglés, por código (también uno que no está en la lista; uno inválido no) y por el símbolo; elegir, insertar (el cuadro sigue abierto), recordar los usados y doble clic en los resultados |
| Playwright | `frontend/e2e/spreadsheet.spec.ts` (escritorio y Pixel 7) | **Símbolo, casillas e imagen en celda:** buscar «euro» y doble clic (axe en el cuadro), «$» con Insertar; casillas en B1:B3, clic y Espacio, CONTAR.SI, Espacio con las tres (todas marcadas y luego desmarcadas) y Ctrl+Z; imagen en D2 con su texto alternativo; todo sigue después de recargar |
| pytest | `backend/tests/test_spreadsheet_views.py` (4) | **Vistas personalizadas:** leer las vistas guardadas (sin repetidas ni inválidas, lo elegido ordenado) y recortar tramos a la hoja; agregar guarda la selección de la página y lo de cada hoja (inmovilizar, ocultas, filtro, impresión); mostrar quita lo que no tenía, devuelve lo de la página y se deshace en un paso; el filtro se vuelve a aplicar a datos nuevos; sin las casillas no toca lo oculto ni la impresión; reemplazar y eliminar con deshacer; hoja eliminada, duplicar el libro, nombre en blanco, vista que no existe, máximo de 50 y otra organización |
| Vitest | `CustomViewsDialog.test.tsx` (4) | **Vistas personalizadas:** la lista, Mostrar la elegida, Eliminar con confirmación (Cancelar no elimina), la que queda elegida después y sin vistas; Agregar con las dos casillas, nombre vacío o largo, preguntar antes de reemplazar; el aviso del servidor deja el cuadro abierto; en inglés |
| Playwright | `frontend/e2e/spreadsheet.spec.ts` (escritorio y Pixel 7) | **Vistas personalizadas:** sin vistas (axe en el cuadro), «Completa» con B3; fila oculta, fila inmovilizada, sin líneas de cuadrícula, zoom al 150 % y D10 en «Trabajo» (sin impresión); mostrar «Completa» devuelve todo; Ctrl+Z y Ctrl+Y; después de recargar, «Trabajo» vuelve; reemplazar con otro nombre en minúsculas y eliminar con confirmación |
| Vitest | `model/split.test.ts` (5) | **Dividir ventana:** los paneles con cada división, el que queda activo y qué desplazamiento sigue cada uno; dividir arriba y a la izquierda de la celda activa sin mover nada (también desplazada), solo a un lado desde la primera fila o columna que se ve y en cuatro desde la primera celda; una barra cerca del borde se acerca y sin lugar no se divide; mover una barra deja en su lugar lo del otro panel y cerca de un borde la quita (queda lo del panel de abajo o de la derecha) |
| Playwright | `frontend/e2e/spreadsheet.spec.ts` (escritorio y Pixel 7) | **Dividir ventana:** desde D5, cuatro paneles con D5 al principio del de abajo a la derecha (axe sin problemas graves; títulos solo arriba y a la izquierda); un clic en un panel elige en todos y lo escrito va ahí; los paneles de una fila bajan juntos y los de una columna van juntos a los lados, sin mover los otros; la barra se mueve con las flechas y doble clic quita la vertical (quedan dos paneles); el menú la quita; con la fila superior inmovilizada, Dividir avisa |
| Vitest | `model/areas.test.ts` (7), `GoToSpecialDialog.test.tsx` (4), `commands.test.ts` | **Varias áreas e Ir a especial:** Ctrl+clic agrega un área (también una columna completa) y Mayús cambia solo la actual; una celda en dos áreas cuenta una vez; lo encontrado queda elegido (la celda activa sigue si quedó dentro; el orden se conserva); Enter, Mayús+Enter y Tab recorren las áreas; las áreas quedan dentro de la hoja al eliminar filas; el cuadro (opciones de Excel, tipos de valor, niveles, «Iguales a la celda activa», sin tipos no busca, sin resultados avisa y sigue abierto, en inglés también); lo que se manda (sin rangos con una celda); borrar y ocultar con varias áreas en un solo cambio; la lista de comandos de un solo rango |
| Playwright | `frontend/e2e/spreadsheet.spec.ts` (escritorio y Pixel 7) | **Ir a especial y varias áreas:** Celdas en blanco dentro de A1:B5 (axe en el cuadro; «3 celdas elegidas, en 2 áreas.»; el cuadro de nombre muestra la activa); Enter recorre A2, A3, A5 y vuelve; Ctrl+Enter con `=A1` llena cada hueco con el de arriba; Copiar avisa con varias áreas; Seleccionar constantes en toda la hoja y Negrita (las fórmulas no cambian); Seleccionar fórmulas, Suprimir y deshacer; sin resultados el cuadro avisa; en escritorio, Ctrl+clic y Suprimir en dos celdas separadas y un clic normal que deja una sola; todo sigue al recargar |
| pytest | `backend/tests/test_spreadsheet_pivot_charts.py` (7) | **Gráficos dinámicos:** lo que dibuja cada tabla dinámica (categorías sin subtotales ni totales, un elemento contraído como una categoría, una serie por columna de elementos con los nombres unidos, «Total» sin filas, nada sin valores); el modelo (sin series solo si es dinámico, no de dispersión); el gráfico sigue a su tabla dinámica al cambiar filas y columnas, actualizar e insertar filas, conservando el color de cada serie; deshacer exacto; un gráfico de una tabla dinámica que no existe se rechaza; duplicar la hoja; eliminar la tabla dinámica o borrar su contenido se lleva el gráfico (y deshacer lo devuelve); la tabla dinámica y su gráfico en una hoja nueva en un solo cambio; vista previa; **XLSX** con `pivotSource` de ida y vuelta (también vacío y al importar como hoja renombrada), sin su tabla dinámica queda como gráfico normal (aviso); **LibreOffice** lo abre como gráfico normal |
| e2e | `frontend/e2e/spreadsheet.spec.ts` (pivot charts) | **Gráficos dinámicos** en escritorio y Pixel 7: Insertar → Gráfico dinámico sobre datos crea la tabla dinámica y su gráfico (vacío, con su aviso); el gráfico sigue a los campos (sin subtotales, categorías de dos niveles); «Cambiar entre filas y columnas» cambia los campos y Ctrl+Z lo deshace; «Seleccionar datos» avisa; «Analizar» → Gráfico dinámico sin dispersión, circular con vista previa (axe); recargar; eliminar la tabla dinámica se lleva sus gráficos y Ctrl+Z los devuelve |
| pytest | `backend/tests/test_db_scope.py` (1) | Toda ruta confirma su transacción antes de responder |
| Vitest | `model/model.test.ts`, `model/paste.test.ts`, `model/formula.test.ts`, `model/names.test.ts`, `model/print.test.ts`, `model/find.test.ts`, `model/sort.test.ts`, `model/filter.test.ts`, `model/validation.test.ts`, `model/condformat.test.ts`, `model/color.test.ts`, `commands.test.ts`, `Validation.test.tsx`, `CondFormat.test.tsx`, `CondManager.test.ts`, `SortDialog.test.tsx`, `ShiftCellsDialog.test.tsx`, `TextLayout.test.tsx`, `model/tables.test.ts`, `TableDialogs.test.tsx`, `TableDesign.test.tsx`, `AdvancedFilterDialog.test.tsx`, `CellStyleGallery.test.tsx`, `model/cellStyles.test.ts`, `LinkDialog.test.tsx`, `model/outline.test.ts`, `OutlineDialogs.test.tsx`, `model/evaluate.test.ts`, `model/watches.test.ts`, `model/drawings.test.ts`, `model/charts.test.ts`, `model/pivots.test.ts`, `PivotDialogs.test.tsx`, `Slicers.test.tsx`, `EvaluateDialog.test.tsx`, `WatchPanel.test.tsx`, `WorkbookPage.test.tsx`, `lib/download.test.ts` | **Tablas dinámicas:** agregar un campo (números a Valores con Suma, lo demás a Filas), mover entre áreas con «Σ Valores» solo en filas o columnas, quitar, el nombre siguiente sin repetir en el libro, los botones de la hoja leídos de lo que manda el servidor; el cuadro «Crear tabla dinámica» (hoja nueva, hoja existente con «Reemplazar» y el rango, origen rechazado, mover), la lista de campos (agregar, mover, quitar, solo lectura), «Configuración de campo de valor», «Configuración de campo» (agrupar fechas y números con su validación), «Opciones» y el filtro de un campo; cada comando de los menús Analizar y Diseño llama a la tabla dinámica. **Segmentaciones:** lo que queda elegido con cada clic (uno solo, agregar y quitar con selección múltiple, todos o ninguno = sin filtro, nada si no cambia), la operación exacta, los campos que se ofrecen (sin los agrupados por fechas en un área), los nombres como Excel, los valores por omisión y los colores de los 12 estilos; el dibujo (los elegidos y los atenuados al final, clic y Ctrl + clic, «Borrar filtro», «Selección múltiple», nada en solo lectura, escalado con el zoom, el aviso si ya no está su destino) y los cuadros Insertar (una casilla por campo, en su orden; sin elegir avisa), Configuración (cada opción y las columnas de 1 a 20) y la lista de elementos (sin datos lo dice, «(Seleccionar todo)», ninguno avisa); cada comando llama a la segmentación. **Gráficos:** referencias como Excel (escribir, leer y normalizar lo que se escribe en Seleccionar datos), encabezados, categorías y orientación adivinados, una serie por columna o por fila, X y tamaños en dispersión y burbujas, los recomendados en el orden de Excel, pasos «redondos» del eje que empiezan en cero, límites fijos, unidad mayor y escala logarítmica, apilar positivos arriba y negativos abajo y el 100 %, porciones desde arriba sin negativos ni vacías, los colores del tema de Office, cambiar tipo conservando las series y su formato, lo que falta en un gráfico guardado y el título automático. **Objetos de dibujo:** el ancla de ida y vuelta con zoom, la celda bajo un punto, cambiar de tamaño con cada controlador (conservar proporción y el lado opuesto fijo aunque esté girado), girar de 15 en 15°, las alineaciones y distribuir, grupos (miembros juntos en el orden), traer y enviar, duplicar (ids, nombres y grupos nuevos), nombres siguientes y valores por omisión, el trazo de las 31 formas sin valores inválidos. **Evaluar fórmula:** lo subrayado y el último valor en cursiva, avanzar hasta el resultado y reiniciar, entrar y salir (una sola vez por celda, hasta 32 niveles), los avisos (ALEATORIO, inválida, demasiados pasos), el error del servidor y en inglés. **Ventana de inspección:** agregar sin repetir (y el límite de 500), eliminar, la operación exacta; el panel con sus columnas, agregar la selección, eliminar las marcadas, «Ir a», sin botones para quien solo puede ver y en inglés. **Esquema y subtotales:** niveles y grupos como el servidor, la fila de resumen (debajo, arriba o fuera de la hoja), el grupo de Mostrar y Ocultar detalle; los cuadros Agrupar (filas o columnas), Configuración del esquema y Subtotales (lo que propone, las funciones en el orden de Excel, la operación exacta, al menos una columna, «Quitar todos», en inglés); los comandos de Datos y Vista con sus atajos. **Hipervínculos:** las mismas direcciones que el servidor (seguras y normalizadas), `safeHref` solo abre lo que pasa las reglas, correos con asunto, el lugar de un vínculo (hoja y celda, celda de esta hoja, nombre definido o ya inexistente) y el cuadro con lo que la celda ya tiene; el cuadro: una página (celda vacía muestra la dirección, `www` con https, información en pantalla), el texto sin cambios no se reescribe, dirección insegura con su error, un lugar de otra hoja (celda inexistente rechazada) o un nombre, un correo con asunto, varias celdas y una fórmula conservan su texto, modificar, quitar, el error del servidor y en inglés; Insertar → Hipervínculo abre el cuadro. **Estilos de celda:** el catálogo en el orden de Excel por grupo, el cambio de cada estilo igual al del servidor («Normal» sin `cn`), las partes con colores de énfasis; la galería (grupos, el estilo actual marcado, cada muestra con sus colores y las de número con su formato, flechas, nombres en español e inglés), el alto de fila que pide cada tamaño de letra, y el color de texto que se aclara sobre la hoja oscura sin cambiar el tono. **Filtro de tablas:** el rango del filtro de una tabla (sin la fila de totales; sin botones o sin encabezados no hay), los filtros de la hoja en orden, las filas filtradas de la hoja y de cada tabla unidas (también tablas sin `autofilter`), las operaciones con la tabla, la casilla «Botón de filtro» con su comando; en la página, el botón de la tabla pide su lista y envía el criterio con la tabla, «X de Y registros», Borrar filtro de la tabla y Ctrl+Mayús+L que quita y pone sus botones. **Tablas:** los 60 estilos con su encabezado y totales, tintes del tema iguales al servidor, Estilo medio 2 como Excel (encabezado, bandas y líneas una sola vez), la doble línea de los totales, bandas entre lo que se ve y las partes de cada opción, líneas grises en pantalla y negras en papel, sin estilo y formato propio encima; el rango de «Crear tabla» como Excel, la tabla y la columna de una celda de totales, la fórmula SUBTOTALES de cada función y la función que muestra una celda; la galería (grupos, la muestra de la tabla activa marcada, «Ninguno», cada muestra con su propio estilo, flechas) y «Crear tabla» (rango propuesto, con y sin encabezados, otra hoja rechazada, error del servidor); «Diseño de tabla» solo dentro de una tabla y al final, casillas con su estado, pendientes como «Próximamente», flechas entre opciones y casillas, y el cuadro «Cambiar el tamaño de la tabla» (rango actual, la regla como descripción, sin casilla de encabezados). Texto: la caja del texto girado y vertical (y el ajuste automático con ella), la alineación «General» según el ángulo como Excel, cuánto se reduce la letra (nunca con «Ajustar texto»), el dibujo de sub/superíndice, girado y vertical, la orientación como una sola propiedad y el diálogo «Orientación del texto» (grados enteros de -90 a 90, los grados de cada opción) en español e inglés, y los comandos que ponen y quitan cada formato; Insertar y Eliminar celdas: lo que propone Excel según la forma de la selección, filas o columnas completas sin preguntar, las operaciones exactas (también «toda la fila» con el filtro y con la hoja entera seleccionada) y el diálogo en español e inglés; Formato condicional: escalas de la galería (del color más bajo al más alto, percentil 50 en medio), cambiar entre 2 y 3 colores, iconos repartidos en porcentajes iguales, cada tipo de regla vacío como «Nueva regla», las opciones de promedio en ambos sentidos, el primer valor que falta antes de enviar, solo lo que usa cada tipo, el formato que se suma (y el «no» que quita); «Mayor que…» con el formato que calcula el servidor en la cuadrícula; las galerías que se aplican al momento y el error del servidor en su campo; el administrador (selección u hoja, mover, editar, «Se aplica a» y eliminar) y su columna «Regla» como la de Excel; Ordenar: el foco va al nivel nuevo aunque la página se redibuje al mismo tiempo; Validación de datos: el aviso «Detener» no guarda y Reintentar vuelve a la celda con lo escrito; «Advertencia» guarda con Sí e «Información» se puede cancelar; el cuadro arma una lista (y muestra los errores de cada campo que manda el servidor) y la lista desplegable escribe el elemento elegido; preguntas al ampliar una regla o reemplazar varias y «Borrar todos»; círculos (el de una celda corregida se quita) y una hoja sin reglas; Ctrl+Z justo después de escribir espera la respuesta del servidor y deshace ese cambio; Filtrar: tramos ocultos unidos y búsqueda binaria, conteo de registros, tramos visibles para eliminar, operaciones, «Por valores» (marcar y criterio), «Por condición» (opciones por tipo, criterio, avisos y volver a abrir como estaba), fechas del libro (y las ISO de un filtro importado) ↔ campo de fecha; en la página, Ctrl+Shift+L, por valores, aviso sin nada marcado, por condición con aviso sin valor, «X de Y registros», Borrar filtro y quitarlo; Filtrar, Borrar y Volver a aplicar usan el mismo flujo y eliminar filas solo quita las visibles (con un límite de tramos); Buscar: orden por filas o columnas, siguiente / anterior con vuelta al final; Ctrl+F busca en el servidor, va a la coincidencia sin quitarle el foco al panel, no repite la búsqueda si el libro no cambió, «Reemplazar todos» envía la operación exacta y queda para deshacer, Escape devuelve el foco a la hoja; Paginación como Excel (papel y orientación, columnas ocultas, ajustar a 1 página de ancho o a una sola página, nunca agrandar, saltos manuales, títulos repetidos), códigos de encabezado y pie, títulos escritos a mano; importar datos en la celda seleccionada (lo que se envía y «Deshacer» activo); reglas de nombres, referencia fija de la selección, ámbito, destino y sugerencias de nombres; «Definir nombre» desde el menú (con validación en el diálogo), Administrador de nombres, «Ir a» y el cuadro de nombres; direcciones A1, formatos numéricos, portapapeles TSV/HTML; pegado externo y vista inmediata; **toda opción disponible ejecuta algo** y tiene texto en es/en; operaciones exactas; escribir en una celda envía un lote y muestra el valor del servidor; opciones pendientes desactivadas; Observador solo lectura; lista y creación de libros; F4 y convertir todas las referencias (sin tocar los nombres de columna de una tabla, `Tabla1[Q1]`), sugerencias y sintaxis de funciones, rango de Autosuma; Autosuma con un rango seleccionado (nunca encima de datos); importar desde la lista con el informe y abrir el libro; descargar la hoja como CSV desde el menú; nombre del archivo descargado con acentos |
| Playwright | `frontend/e2e/spreadsheet.spec.ts` (escritorio y Pixel 7) | **Tablas dinámicas:** Insertar → Tabla dinámica desde una celda (propone `='Hoja 1'!$A$1:$C$5` y hoja nueva; axe en el cuadro y en la lista de campos), el recuadro de la tabla vacía, marcar Región y Ventas («Etiquetas de fila», «Suma de Ventas», Norte 30, Sur 12, «Total general» 42), escribir en una celda de la tabla se rechaza con su aviso, cambiar el origen y «Actualizar» (120 y 132), agregar Producto desde la lista de campos y contraer Norte con su «−», filtrar Sur con el botón de «Etiquetas de fila», formato tabular y Ctrl+Z, recargar, «Eliminar tabla dinámica» con confirmación y Ctrl+Z. **Segmentaciones:** sin una tabla o tabla dinámica en la celda activa avisa; Analizar tabla dinámica → Segmentaciones de «Producto» (un campo fuera del informe; axe en el cuadro), un clic filtra la tabla dinámica (15), Ctrl + clic agrega el otro (sin filtro, 42), otro clic elige solo ese (27) y Ctrl+Z lo deshace, «Selección múltiple»; la pestaña «Segmentación»: la lista de elementos con casillas (axe), «Borrar filtro», la configuración (título «Artículo», 2 columnas, estilo oscuro; axe); lo elegido y la segmentación siguen al recargar; una segmentación de una tabla (Diseño de tabla → Segmentaciones) oculta sus filas y «Borrar filtro» del encabezado las regresa. **Gráficos:** Insertar → Gráfico desde una celda (los recomendados con columnas agrupadas, la vista previa del servidor, axe, «Próximamente» en Superficie), los valores que cambian al escribir en la celda, una fila insertada que agranda el rango (y Seleccionar datos que lo muestra), cambiar a línea con marcadores y deshacer, el panel Formato con título y línea de tendencia con su ecuación, cambiar entre filas y columnas, Guardar como imagen (un PNG «Gráfico 1.png»), recargar, Supr y Ctrl+Z. **Objetos de dibujo:** la galería de formas (axe), dibujar un rectángulo arrastrando y escribir en él, moverlo con Mayús+→, un cuadro de texto con Intro, un ícono buscado («estrella», axe), una imagen elegida como archivo, el panel de selección (orden, ocultar y mostrar, axe), agrupar con Ctrl+clic, alinear arriba desde el panel Formato, desagrupar, relleno y texto alternativo, eliminar y deshacer, recargar (todo sigue) y seleccionar con un marco. **Evaluar fórmula e inspección:** Fórmulas → Evaluar fórmula con `=A2+1` (la referencia de la celda, lo subrayado, axe en el cuadro), entrar a la fórmula de A2, evaluarla y salir con su valor, cada paso hasta el resultado y «Reiniciar»; una celda sin fórmula avisa; la ventana de inspección: agregar A2 (Hoja, Celda, Valor y Fórmula; axe en el panel), el valor que cambia al editar A1, «Ir a», que siga al recargar, eliminar y deshacer. **Agrupar y subtotales:** Datos → Subtotales desde una celda (lista A1:C6, propone Región, Suma y Monto; axe en el cuadro), los subtotales y el total general con su fórmula, el botón de nivel 2 deja solo los resúmenes, el «+» de un grupo, Ocultar y Mostrar detalle desde la fila de resumen, Alt+Shift+→ pregunta y agrupa la columna B, contraerla con su «−», Ctrl+8, que todo siga al recargar, «Quitar todos» y deshacer. **Hipervínculos:** Ctrl+K con el texto de la celda (axe en el cuadro), una dirección insegura rechazada, `www` que se abre como https en otra pestaña sin acceso a REQUIEM, la tarjeta con la información en pantalla; Insertar → Hipervínculo a un lugar del libro en una celda vacía (muestra el lugar), seguirlo desde la tarjeta, con Ctrl+clic y con Alt+Intro; modificar desde la tarjeta, quitar (el texto se queda) y deshacer, y que siga al recargar. **Estilos de celda:** la galería desde Inicio (axe), «Bueno» con sus colores y el formato de número que ya tenía, «Millares» y «Porcentaje», «Título» (más claro en la hoja oscura y la fila crece), el estilo actual marcado, deshacer y que siga al recargar. **Filtro avanzado:** el cuadro trae la lista desde una celda (axe en el cuadro), filtra en el lugar sin botones con «X de Y registros», cambiar los criterios no vuelve a filtrar hasta «Volver a aplicar», «Borrar filtro» y deshacer, copiar a otro lugar y otra vez al mismo con «Reemplazar», y al recargar sigue igual. **Filtro de una tabla:** la tabla nueva trae botones en sus encabezados; por valores (axe en la ventana) oculta las filas y la fila de totales suma solo lo que se ve, «X de Y registros», sigue al recargar; Borrar filtro y ordenar desde el botón (la fila de totales se queda abajo) son de la tabla; Datos → Filtrar dentro de la tabla quita sus botones y la casilla «Botón de filtro» (desmarcada) los regresa. **Tablas:** Insertar › Tabla desde una celda (propone `=$A$1:$C$4` con encabezados), colores del Estilo medio 2 en la cuadrícula, `=SUMA(Tabla1[Cantidad])`; la galería dentro de la tabla (estilo actual marcado), Estilo medio 3 y deshacer; «Diseño de tabla» solo dentro de la tabla; cambiar tamaño (un rango que mueve el encabezado se rechaza con el aviso) para sumar la columna de al lado; renombrar (la fórmula cambia); la fila de totales («Total» y la suma) con axe en el menú, «Máx.» desde la flecha de la celda y Alt+↓ con la función actual marcada; recargar; quitar las bandas y deshacer; convertir en rango (confirmación, colores conservados, referencias a celdas, sin flecha de totales) y que siga al recargar. **Texto:** superíndice y subíndice desde Inicio (uno quita al otro), «Orientación del texto» con ángulo ascendente (vista previa, axe en el cuadro; el texto empieza abajo a la izquierda), un ángulo fuera de rango rechazado y -30° (a la derecha), texto vertical en lugar del giro, «Reducir hasta ajustar» (la letra se achica hasta caber), deshacer y rehacer, y que todo siga al recargar. **Insertar y eliminar celdas:** Inicio → «Insertar celdas…» con B2:C2 (propone hacia abajo, axe en el cuadro), solo bajan B y C y la fórmula sigue a su celda, deshacer; una fila completa se inserta sin preguntar; Ctrl+- con A1:A3 (propone hacia la izquierda) y que todo siga al recargar. **Formato condicional:** una regla rápida, barras e iconos desde las galerías, una regla de fórmula, el administrador, deshacer, recargar y borrar, con axe en los cuadros. **Validación de datos:** una lista con su mensaje de entrada (axe en el cuadro), la flecha y Alt+↓ / Fin / Enter, el aviso «Detener» con Reintentar, rodear con un círculo y borrar los círculos, el círculo que se va al corregir, «Borrar todos» y deshacer, y que todo siga al recargar. **Filtrar:** Datos → Filtrar con una celda (toma el bloque y pone un botón por título), por valores (axe en la ventana), por condición («Mayor que»), «X de Y registros», borrar contenido con filas ocultas (solo lo visible), Borrar filtro, ordenar desde el botón de la columna, recargar y quitarlo. **Ordenar:** escribir columnas seguidas con Enter (también empezando con Ñ), de A a Z con una celda (todo el bloque sin el encabezado; la fórmula viaja con su fila), deshacer, diálogo con dos niveles (axe), advertencia con datos al lado y ampliar la selección, y que todo siga al recargar. **Buscar y reemplazar:** Inicio → Buscar, siguiente y anterior (Shift+Enter) con vuelta al final, «Buscar todos» en los valores del libro (incluye el resultado de una fórmula y otra hoja) e ir a otra hoja desde la lista, axe; Ctrl+H, reemplazar solo la coincidencia actual, «Reemplazar todos» con recálculo de la fórmula que leía la celda, Escape y deshacer con Ctrl+Z; recuerda lo buscado. **Impresión:** orientación y pie «Página X de Y» con los botones de códigos, área de impresión con la selección, vista previa (2 páginas con su pie, axe), imprimir con **el PDF real que genera el navegador** (2 páginas), salto manual y vista de saltos de página. **Importar datos:** un CSV como hoja nueva y en la celda seleccionada, con deshacer y axe. **Más formatos:** descargar JSON, SQL y XML de Excel 2003 (desde Desarrollador → Exportar XML, con axe) y revisar su contenido; importar una página web guardada como `.xls`. **Nombres:** definir desde el menú y desde el cuadro de nombres, recálculo de fórmulas que ya los usaban, sugerencia al escribir, renombrar en el administrador (cambia en las fórmulas) y deshacer, eliminar y deshacer, ir a un nombre y que todo siga al recargar, axe en ambos diálogos. **Archivos:** descargar el libro como XLSX y ODS y la hoja como CSV (descarga real del navegador), volver a importar el XLSX y el ODS, mismas cifras y cada fórmula comprobada, axe en ambos diálogos. **Fórmulas:** escribir en minúsculas y ver el resultado del servidor, recálculo al cambiar un precedente, sugerencias (una sola lista, **axe sin violaciones con la lista abierta**), F4, «Insertar función», Autosuma (Alt+=), mostrar fórmulas, errores con explicación e «Ir», precedentes/dependientes y que todo siga al recargar. **Núcleo:** crear libro, escribir moneda y porcentaje, negrita, insertar fila y deshacer, copiar y pegar con el teclado, estadísticas, opciones «Próximamente», hojas, recargar y que todo siga; renombrar, duplicar, papelera y restaurar; sin desborde horizontal, sin errores de consola y **sin violaciones graves de axe** |
| Auditoría | `frontend/e2e/audit.spec.ts` | `/sheets` incluida en la revisión de todas las pantallas |
| pytest | `backend/tests/test_spreadsheet_data_tools.py` (9) | **Herramientas de datos (servidor):** quitar duplicados (columnas, encabezados, ocultas, combinadas, deshacer), texto en columnas (reglas, formatos, reemplazo), limpieza (códigos que no se vuelven números), estadísticas y consolidar (posición, rótulos, traslape) |
| Vitest | `DataTools.test.tsx` (6), `model/flashfill.test.ts` (4), `model/textcols.test.ts` (2) | **Herramientas de datos:** cada cuadro y su confirmación; patrones de Relleno rápido y cuándo no hay; la vista previa parte igual que el servidor |
| Playwright | `frontend/e2e/spreadsheet.spec.ts` («data tools», 6 en escritorio y Pixel 7) | **Herramientas de datos** de punta a punta, con axe en cada cuadro |
| pytest | `backend/tests/test_spreadsheet_ai.py` (36), `test_spreadsheet_spelling.py` (4) | **IA en la hoja (servidor):** preguntas y su fórmula exacta, lo que no se entiende, cuentas por fila, propuesta vencida, permisos, otra empresa, límite del plan, deshacer; con un modelo simulado: fórmula revisada, respuestas malas, cifras inventadas, valores solo con permiso y caída del proveedor. **Ortografía** |
| Vitest | `AIPanel.test.tsx` (6), `SpellingDialog.test.tsx` (3) | Aceptar, elegir partes, permiso para compartir, Observador, respuesta tardía e historial; ortografía |
| Playwright | `frontend/e2e/spreadsheet-ai.spec.ts` (3 en escritorio y Pixel 7) | **IA y ortografía** de punta a punta con axe. En las pruebas no hay clave: contestan las reglas |

## 6. Limitaciones conocidas (Fases 1 a 6)

IA en la hoja (ver 2.32):

- **No se ha probado con un modelo real**: falta la clave del proveedor. Las pruebas usan un modelo simulado.
- Las reglas entienden una tabla a la vez y peticiones directas; no periodos («enero a marzo», «últimos 7 días»),
  exclusiones («sin Acme»), «top 3» ni crecimiento. En esos casos lo dicen, o contesta el modelo si está configurado.
- «Quién vendió más» necesita que se nombre la columna («qué vendedor…»), y con varias columnas de números hay que decir cuál.
- «Valores distintos» se contesta, pero no se propone como fórmula.
- Ortografía revisa una hoja a la vez (hasta 50,000 celdas y 500 palabras por revisión) y no revisa gramática.
- Diccionario y Sinónimos siguen como «Próximamente»: falta una fuente en español que se pueda incluir legalmente.

Gráficos (ver 2.23):

- En ODS todavía no viajan (son documentos incrustados con su propio `office:chart`): al descargar como ODS no se
  incluyen y los de un ODS importado quedan en el informe; en XLSX sí (ver 2.23). Las hojas de gráfico de Excel
  (un gráfico como pestaña propia) no se importan.
- En XLSX, histograma, Pareto, cascada y embudo llevan los valores ya calculados: en Excel o LibreOffice no cambian si
  cambian las celdas (en REQUIEM sí, al volver a importarlo). Un gráfico de burbujas sin rango de tamaños sale vacío
  en LibreOffice (no lee los tamaños escritos en el gráfico; Excel sí). Circular guarda solo la serie que dibuja.
- Al importar, el título que Excel toma de una celda distinta del nombre de la serie queda como texto fijo, y las
  etiquetas, colores y marcadores de un punto suelto no se leen.
- Faltan los tipos Superficie, Mapa, Minigráficos (gráficos dentro de una celda), Rectángulos (treemap), Proyección
  solar, Cajas y bigotes y Cotizaciones; aparecen como «Próximamente» o no aparecen. Los gráficos dinámicos están
  en 2.24.
- No hay barras de error, líneas de máximos y mínimos, barras ascendentes y descendentes, tabla de datos, ejes de
  fechas por días, etiquetas desde un rango de celdas, formato de un punto suelto, efectos (sombra, 3D), degradados,
  ni estilos de gráfico (solo las paletas de color); filtrar categorías y series se hace con «Seleccionar datos» o
  «Ocultar» en cada serie.
- Las etiquetas largas se recortan en lugar de ajustarse en varias líneas, y el ancho del texto se estima (la letra
  es la de Excel si el equipo la tiene: Calibri o Carlito).
- No se imprimen ni salen en el PDF (igual que los demás objetos); «Guardar como imagen» da el PNG.

Objetos de dibujo (ver 2.22):

- ODS guarda las imágenes y los íconos, pero no las formas ni los cuadros de texto (se pierden al descargar como ODS y
  las de un ODS quedan en el informe). Los íconos viajan como imagen (PNG), así que en Excel no se pueden recolorear.
- No hay copiar y pegar de objetos ni entre libros: «Duplicar» (Ctrl+D) hace la copia en la misma hoja.
- No hay formas libres, conectores que siguen a las formas, efectos (sombra, brillo, 3D), degradados, recortar
  imágenes ni WordArt; las formas de Excel sin equivalente quedan en el informe al importar.
- El texto de una forma girada se escribe sin girar (el resultado sí se dibuja girado).
- Un objeto en un panel inmovilizado se recorta en el borde del panel.
- Las imágenes y los objetos no se imprimen todavía ni salen en el PDF, ni viajan en el XML de Excel 2003 ni en HTML.
- «Imagen en celda», «Dibujo» y «Diagrama» siguen como «Próximamente».

Evaluar fórmula y Ventana de inspección (ver 2.21):

- Los pasos se calculan con los valores guardados del libro en ese momento; con ALEATORIO o ALEATORIO.ENTRE pueden no
  coincidir con lo que muestra la celda (el cuadro lo avisa). Hasta 500 pasos por fórmula.
- Una matriz muy grande se muestra con sus primeros elementos.
- Las inspecciones siguen a las filas y columnas que se insertan o eliminan, pero no a cortar y pegar ni a ordenar.
- ODS no guarda inspecciones (LibreOffice no las tiene) y tampoco viajan en el XML de Excel 2003 ni en HTML.

Agrupar y subtotales (ver 2.20):

- No hay «Autoesquema» (crear el esquema a partir de las fórmulas) ni «Estilos automáticos» del esquema.
- El margen del esquema no se imprime (como Excel) y Ctrl+8 lo oculta solo en esta vista (no se guarda con el libro).
- Subtotales trabaja con una lista por vez (hasta 1,000 grupos) y no dentro de una tabla, como Excel.
- El esquema no viaja en el XML de Excel 2003 ni en HTML.

Hipervínculos (ver 2.19):

- La función HIPERVINCULO muestra su texto, pero la celda todavía no abre la dirección que calcula la fórmula.
- Un lugar del libro no cambia si después se renombra la hoja (Excel tampoco): el vínculo avisa que ya no existe.
- No se registran vínculos «visitados» (Excel los pone morados al seguirlos) ni hay vínculos a archivos o a otros
  libros (por seguridad).
- LibreOffice descarta la información en pantalla al abrir un XLSX o un ODS, y en ODS no guarda el vínculo de una
  celda con número; al guardar en `.xls` agrega una diagonal final a las direcciones (`https://n.mx/`). Una celda
  vacía con vínculo no se escribe en ODS. Al descargar HTML, los lugares del libro quedan como texto.

Estilos de celda (ver 2.18):

- Solo los 47 estilos integrados: todavía no hay «Nuevo estilo de celda», «Modificar» ni «Combinar estilos». Los
  estilos propios de un archivo llegan con su formato y un aviso, pero sin su nombre; los estilos propios de
  LibreOffice (Bueno, Encabezado…) llegan solo con su formato.
- Al guardar en XLSX no se escriben las casillas «El estilo incluye» de Excel (`applyX` de `cellStyleXfs`): la celda
  lleva todas sus partes escritas, así que se ve igual.
- Las filas que crecen por un estilo o una letra más grande quedan con alto propio (no vuelven a achicarse solas).
- Las muestras de la galería usan los colores exactos de Excel aunque algunos tengan poco contraste (son
  decorativas: el nombre se lee aparte).

Tablas con formato (en desarrollo, ver 2.16):

- ODS, XML de Excel 2003 y HTML no tienen tablas: al descargar, cada tabla sale como celdas con su aspecto y sus
  referencias escritas como celdas (mismos resultados); en el ODS, además, como rango de base de datos con su nombre.
  Al importar un ODS, sus rangos con nombre llegan como celdas con su formato, no como tablas. En XLSX las tablas
  viajan completas, al importar y al descargar.
- Más de 200,000 celdas de tablas en una descarga a ODS, XML de Excel 2003 o HTML: las tablas que ya no caben salen sin
  su aspecto (con el formato propio de sus celdas).
- LibreOffice no dibuja los estilos de tabla de un XLSX (los descarta al abrirlo): ahí la tabla se ve sin estilo,
  aunque conserva la tabla, sus totales y sus referencias.
- LibreOffice cuenta las filas que oculta el filtro de una tabla como ocultas a mano: abre bien el filtro, pero
  `SUBTOTALES(9,…)` (códigos 1 a 11) sobre esas filas da otro resultado que en Excel y en REQUIEM (que no las cuentan);
  con 101 a 111 los tres coinciden. ODS, XML de Excel 2003 y HTML no guardan el filtro de una tabla: sus filas salen
  ocultas a mano.
- No hay estilos de tabla personalizados («Nuevo estilo de tabla» de Excel): se usan los 60 de Excel o ninguno.
- En pantalla, sobre el fondo oscuro de REQUIEM, algunos estilos claros no usan su color de letra (no se leería) y sus
  líneas muy oscuras se ven gris claro; al imprimir y en la vista previa los colores son los de Excel.
- Los atajos de Excel para crear una tabla (Ctrl+T y Ctrl+L) no se usan: el navegador los reserva (pestaña nueva y
  barra de direcciones). Se crea desde «Insertar › Tabla» o la galería.
- Una referencia a una tabla o a una columna que ya no existe da `#REF!` pero conserva su texto (Excel lo cambia por
  `#REF!` para siempre); si la tabla o la columna vuelve (deshacer, o crearla con ese nombre), la fórmula vuelve a
  funcionar.
- Rellenar hacia la derecha no mueve la columna de `Tabla1[Monto]` (Excel la mueve al arrastrar el controlador de
  relleno, aunque no al copiar y pegar).
- La tabla no crece sola al escribir justo debajo o a la derecha (la «autoexpansión» de Excel) ni copia la fórmula de
  una columna calculada a las filas nuevas.
- `[@Monto]` escrito fuera de una tabla se guarda y da `#REF!` (Excel no deja escribirlo). AGREGAR (AGGREGATE)
  todavía no existe.
- Una regla de validación o de formato condicional que nombra una tabla sola, sin corchetes (`=Tabla1`), se calcula
  en REQUIEM, pero el archivo exportado la lleva tal cual.
- Convertir en rango todavía no deja el formato de la tabla en las celdas (Excel lo hace) y copiar una tabla completa
  no crea otra tabla (Excel sí). Cambiar el tamaño con la fila de totales visible no se permite: hay que ocultarla antes.
- Las tablas de un XLSX siguen llegando como celdas normales, con aviso en el informe de importación; al exportar, las
  referencias a tablas se escriben como celdas.

Subíndice, superíndice, orientación y reducir hasta ajustar:

- El subíndice y el superíndice son de toda la celda: REQUIEM todavía no tiene formato para una parte del texto
  (texto enriquecido), así que el de una parte de la celda que llega en un archivo no se importa.
- LibreOffice no tiene subíndice ni superíndice para toda la celda: al abrir un XLSX los convierte en formato del
  texto, que REQUIEM no lee al volver (comprobado con LibreOffice 24.2). LibreOffice también fija la alineación
  «General» del texto girado como izquierda o derecha (se ve igual).
- Excel inclina los bordes de una celda con texto girado; REQUIEM los deja rectos. El texto girado no se ajusta en
  varias líneas por sí solo (los saltos de línea escritos sí se respetan).
- El HTML exportado no reduce el texto (no lleva scripts); la impresión mide con la fuente de la hoja, así que con
  Calibri o Arial la caja del texto girado puede quedar unos píxeles más grande o más chica.

Insertar y eliminar celdas:

- Como en Excel, una regla de validación o de formato condicional que queda a medias en la franja que se mueve sigue
  siendo una sola regla: su fórmula se escribe desde su primera celda, así que una referencia relativa de una celda
  que se movió lee la posición que le corresponde ahora (no la celda que leía antes).
- No se puede partir una combinación ni el rango del filtro (Excel tampoco lo permite con las tablas); hay que
  seleccionar la combinación completa (o todo el rango del filtro) o quitarla antes.
- Con el filtro ocultando filas, desplazar celdas mueve también las ocultas (para eliminar solo lo visible está
  «Eliminar filas»).

Formato condicional:

- Los iconos son dibujos de REQUIEM con los colores de Excel (no las imágenes de Excel); no hay conjuntos de iconos
  mezclados a mano (los de un archivo se avisan y no se importan). Las barras de datos no tienen longitud mínima ni
  máxima propia (siempre de 0 a 100 % del ancho), borde ni dirección.
- El texto rojo de los formatos rápidos es más claro que el de Excel, para leerse sobre la hoja oscura.
- No hay formato condicional en tablas dinámicas (llega con ellas). Con el sistema de fechas 1904 de Mac, los números
  de serie escritos en las reglas de un XLSX (por ejemplo, «entre 45000 y 46000») no se corrigen al importar.
- XML de Excel 2003: no lleva formato condicional (al importar se avisa; al exportar no se escribe).
- ODS: LibreOffice no tiene «Detener si es verdad», ni «>» en los umbrales de los iconos (siempre «>=»), ni
  desviaciones estándar en el promedio: REQUIEM no escribe lo primero, escribe «>=» y escribe la desviación como la
  fórmula que hace lo mismo (vuelve como regla de fórmula). Las fechas «este año», «el año pasado» y «el año próximo»
  de LibreOffice no existen en Excel ni en REQUIEM: se avisan. Al exportar solo se escriben las reglas de LibreOffice
  (`calcext`), no las condiciones de ODF 1.2.
- Lo que LibreOffice 24.2 pierde (comprobado): al abrir un XLSX, la desviación estándar del promedio, «Invertir» y
  «>» en los iconos y la regla de Excel 2010+ que lee otra hoja; lee «Comienza con» una celda como el texto `$M$1` y
  pone al final las reglas de la extensión x14. Al abrir un ODS no lee «Mostrar icono únicamente» ni los conjuntos de
  iconos propios (con los que se guarda «Invertir»). Al guardar en XLSX deja sin texto las reglas de texto que leen
  una celda y escribe sin duplicar las comillas de adentro de un texto (REQUIEM lo lee bien de su atributo).

Validación de datos:

- No hay «Pegado especial → Validación» todavía (pegar todo lleva la regla y pegar valores no la toca).
- En XLSX no caben una lista escrita a mano con un elemento que lleva coma (libros con coma decimal) ni un límite de
  más de 255 caracteres: al exportar esa regla se omite (en ODS sí se guarda). El XML de Excel 2003 no lleva
  validación: al importar se avisa y al exportar no se escribe.
- ODS: una lista que LibreOffice muestra ordenada se muestra como está escrita; una macro en lugar del mensaje de
  error queda como «Detener»; se ignora la hoja de la celda base (LibreOffice a veces escribe otra). LibreOffice, al
  guardar en XLSX una regla de columna completa, la recorta cerca de lo usado (por ejemplo, L1:L1001), también con
  sus propios archivos.
- «Rodear con un círculo datos no válidos» revisa hasta 50,000 celdas con datos y marca hasta 1,000 (Excel marca 255);
  los círculos no se guardan (como en Excel). La lista desplegable muestra hasta 10,000 elementos.

Filtrar:

- Copiar, cortar, pegar y rellenar un rango filtrado incluyen las filas ocultas (Excel copia solo las visibles).
- La lista «Por valores» es plana: las fechas no se agrupan por año, mes y día como en Excel. Muestra hasta 10,000
  valores distintos (como Excel) y dibuja 1,000 a la vez (el buscador encuentra los demás).
- SUBTOTALES ya deja fuera las filas ocultas (ver 2.16 y 2.20); AGREGAR todavía no existe.
- El filtro viaja en XLSX y ODS (ver 2.11), todavía no en el XML de Excel 2003: al importar se avisa y las filas que
  ocultaba siguen ocultas a mano. Un filtro por color «sin relleno» o «automático» no se escribe en XLSX (Excel no
  tiene cómo guardarlo) y LibreOffice no tiene filtros por promedio ni por periodos, así que no se escriben en ODS; en
  ambos casos sus filas sí quedan ocultas. LibreOffice 24.2, al volver a guardar un ODS (también los suyos), cambia
  «10 mejores / inferiores» por «mayor / menor o igual que» sin el valor. Las segmentaciones filtran en la hoja y viajan en XLSX (ver 2.24); las vistas de filtro, que son personales mientras otras
  personas trabajan en la misma hoja, llegan con la colaboración (Fase 11).
- Por condición no filtra por ícono ni por color del formato condicional (Excel sí).

Ordenar:

- Un rango con celdas combinadas no se ordena (Excel lo permite si todas tienen el mismo tamaño).
- Un número guardado como texto (con apóstrofo) se ordena como texto; Excel ofrece convertirlo antes de ordenar.
- No hay orden por ícono ni por color del formato condicional (Excel sí).
- El diálogo muestra hasta 500 columnas (o filas) y 32 colores por columna; las listas escritas a mano se usan en ese
  ordenamiento y no se guardan (Excel las guarda en la computadora).

Impresión:

- El PDF lo genera el navegador con «Guardar como PDF» desde Imprimir; el servidor todavía no genera PDF por sí solo
  (lo necesitarán los reportes automáticos de la Fase 10). Se preparan hasta 300 páginas o 200,000 celdas por vez; para
  más, se pide un área de impresión.
- La configuración de página viaja en XLSX; en ODS y en XML de Excel 2003 todavía no (se exporta sin ella).
- Encabezado y pie: un solo juego para todas las páginas (Excel permite primera página y pares/impares distintos; al
  importarlos se avisa) y sin imágenes. Los códigos de fuente de Excel (`&"Arial,Negrita"`, `&12`) se conservan pero
  no se aplican al imprimir. En la vista de saltos de página las líneas no se arrastran (se cambian con los menús).

Importar y exportar:

- Los binarios `.xlsb` no se pueden importar (se pide guardarlos como `.xlsx`).
- Importar «en la celda seleccionada» trae solo la primera hoja del archivo, sin combinar celdas ni tamaños de filas y
  columnas (el informe lo dice; como hojas nuevas se conserva todo). Las fórmulas que apuntan a otras hojas del archivo
  quedan en `#REF!` si el libro no tiene hojas con esos nombres.
- `.xls` (Excel 97-2003): llegan los valores y el formato, no las fórmulas (quedan sus resultados; el informe lo dice).
  Una página web importada no trae fórmulas ni imágenes. JSON y SQL exportan los valores (no las fórmulas) de la hoja
  actual, con la primera fila como nombres de columna si es texto; las filas vacías no se exportan; en SQL, una celda
  con error en una columna de números se escribe como NULL (el archivo lo indica). El XML de Excel 2003 no tiene
  color de pestaña.
- No se importan: gráficos de ODS (los de XLSX sí, ver 2.23), imágenes del XML de Excel 2003, XLS y HTML (las de XLSX y ODS sí, ver 2.22), tablas
  dinámicas (quedan sus valores), comentarios, hipervínculos a archivos o
  programas (queda el texto; los seguros sí, ver 2.19), filtros, validaciones y formato condicional del XML de Excel
  2003, protección, grupos y configuración de impresión; el informe los cuenta. Las fuentes que REQUIEM no tiene se cambian por la predeterminada; el texto de
  cabeza (más de 90°, solo en ODS) queda horizontal y los rellenos degradados no se aplican.
- La hoja de REQUIEM es oscura: el texto negro automático de Excel se conserva solo sobre celdas con relleno; los
  colores muy oscuros elegidos en Excel pueden leerse mal sobre el fondo oscuro. Sobre un relleno sin color de fuente
  propio, el texto toma un color automático que se lee (oscuro en rellenos claros, claro en rellenos oscuros).
- Las filas sin alto propio toman el alto de REQUIEM (24 px), un poco más altas que en Excel (20 px).
- Al exportar, los nombres de hoja de más de 31 caracteres se recortan (límite de Excel); las fórmulas que REQUIEM no
  puede leer se guardan como texto y las referencias a hojas que no existen como `#REF!`.
- Exportar a CSV/TSV escribe los valores como se ven (con su formato), igual que Excel y Google Sheets.
- ODS: los formatos numéricos con fracciones, eras o trimestres quedan con el formato automático (con aviso); el
  ancho de columna que LibreOffice calcula desde un XLSX puede variar ±10 % por sus fuentes; un `#N/A` escrito a
  mano se guarda en ODS como la fórmula `=#N/A` (igual que LibreOffice).


Cálculo:

- Sin matrices dinámicas: una fórmula devuelve un solo valor (un rango donde va un valor es `#VALUE!`; BUSCARX no
  devuelve filas o columnas completas) y no hay constantes de matriz (`{1;2;3}`).
- Nombres definidos: las referencias de un nombre siempre son fijas (en Excel un nombre con referencias relativas
  depende de la celda que lo usa; al importarlo queda fijo). No se puede escribir un nombre de otra hoja como
  `Hoja2!Nombre`; los nombres de hoja se usan en las fórmulas de esa hoja. ODS no tiene comentarios para los nombres
  (se pierden solo al exportar a ODS). Los nombres ocultos de Excel (por ejemplo, los de Solver) no se importan.
- Sin referencias múltiples (uniones como `(A1:B2;D1:E2)`) ni intersecciones con espacio.
- INDIRECTO solo entiende el estilo A1. TEXTO no aplica fracciones, condiciones (`[>100]`) ni horas acumuladas (`[h]`).
- Una fórmula que apunta a una hoja que no existe queda en `#REF!` aunque después se cree esa hoja: hay que volver a
  escribirla (Excel la conserva como vínculo).
- Las funciones volátiles (HOY, AHORA, ALEATORIO…) se recalculan cuando alguien con permiso de edición cambia o abre
  el libro; quien solo puede ver el libro ve los últimos valores guardados.
- «Calcular hoja» recalcula el libro completo. «Rastrear precedentes/dependientes» muestra una lista con «Ir» en vez de
  flechas sobre la hoja.
- Límite de 100,000 fórmulas recalculadas por cambio; un cambio mayor se rechaza completo, sin dejar nada a medias.
- Las funciones recientes del diálogo «Insertar función» se recuerdan en el navegador, no en la cuenta.

Núcleo:

- Las estadísticas de la barra de estado se calculan con lo cargado; con selecciones muy grandes (más de 40 bloques)
  no se muestran en vez de mostrar un dato incompleto.
- Autoajustar ancho/alto lee hasta ~900,000 celdas de la columna o fila; el alto con texto ajustado es una estimación.
- Una celda combinada que cruza la línea de inmovilizar se dibuja partida (Excel también la muestra así).
- Dos ventanas con el mismo libro no se actualizan en tiempo real: la otra ventana ve los cambios al recargar o al
  detectar un conflicto (tiempo real: Fase 11).
- Las vistas (zoom, líneas de cuadrícula, encabezados, barra de fórmulas, mostrar fórmulas) no se guardan entre visitas.
- En la demostración sin servidor el módulo muestra «disponible en la versión con servidor».

## 7. Siguiente iteración: Fase 7 — Inteligencia de negocios

Las Fases 0 a 6 están terminadas (la 5, en 2.31; la 6, en 2.32). La Fase 4 avanzó en este orden: ~~buscar y reemplazar~~ (✅, ver 2.9),
~~ordenar~~ (✅, ver 2.10), ~~filtrar~~ (✅, ver 2.11, también en XLSX y ODS), ~~validación de datos y listas
desplegables~~ (✅, ver 2.12, también en XLSX y ODS), ~~formato condicional~~ (✅, ver 2.13, también en XLSX y ODS),
~~insertar/eliminar celdas desplazando~~ (✅, ver 2.14), ~~subíndice, superíndice, orientación del texto y reducir
hasta ajustar~~ (✅, ver 2.15), ~~tablas con formato~~ (✅, ver 2.16: el servidor, las referencias estructuradas
con SUBTOTALES, la interfaz, los archivos —XLSX con las tablas, el tema de Office y las referencias como las guarda
Excel; ODS, XML de Excel 2003 y HTML con el aspecto—, el filtro de cada tabla con sus botones y sus segmentaciones,
también en XLSX), ~~filtro avanzado~~ (✅, ver 2.17, también en XLSX y ODS), ~~estilos de celda~~ (✅, ver 2.18, también en
XLSX y ODS), ~~hipervínculos~~ (✅, ver 2.19, también en XLSX, ODS, XML de Excel 2003 y HTML), ~~agrupar y subtotales~~ (✅, ver 2.20,
también en XLSX y ODS), ~~evaluar fórmula y ventana de
inspección~~ (✅, ver 2.21, la inspección también en XLSX), ~~objetos de dibujo: imágenes, formas, íconos y
cuadros de texto~~ (✅, ver 2.22, también en XLSX; en ODS, las imágenes), gráficos (🔧 ver 2.23: el servidor, la
hoja y XLSX están listos; ODS queda para después), tablas dinámicas (🔧 ver 2.24: el servidor, la interfaz
y XLSX están listos, también los gráficos dinámicos y las segmentaciones, en la hoja y en XLSX) ~~Ir a especial y selección de varias áreas~~ (✅, ver 2.25), ~~dividir ventana~~ (✅, ver 2.26), ~~vistas personalizadas~~ (✅, ver 2.27; en XLSX, después), ~~símbolo, casillas e imagen en celda~~ (✅, ver 2.28), ~~colores alternos~~ (✅, ver 2.29), ~~comprobar accesibilidad~~ (✅, ver 2.30) y lo que queda (temas, fondo; ecuación, dibujo y diagrama, para después). Pendientes que se arrastran de la Fase 3: configuración de
página en ODS y PDF generado en el servidor (Fase 10).

## 8. Documento maestro completo: secciones 14 a 28

| Sección | Qué pide | Dónde queda en el plan |
|---|---|---|
| 14 Automation Engine | Macros, scripts, eventos, tareas programadas, condiciones, importaciones/exportaciones, reportes, notificaciones, aprobaciones y flujos; constructor con disparador, condición, acción, parámetros, permisos, confirmación, registro, resultado y manejo de errores | Fase 10. Se reutilizan `app/automations.py` y `app/worker.py` (ya tienen disparadores, aprobación y registro); menú Automatizar ya listado como pendiente |
| 15 Agent Integration | 8 agentes (financiero, datos, inventario, ventas, reportes, pronóstico, auditoría, operaciones) con identidad, permisos, límites, historial, aprobación y errores; lo sensible exige autorización humana | Fase 10 (agentes dentro de la hoja). REQUIEM Control ya tiene el motor de agentes con aprobaciones (`app/agents`) |
| 16 Collaboration Engine | Equipos, roles (propietario, editor, lector, comentador), permisos por hoja, rango y columna, edición simultánea, cursores, comentarios, menciones, versiones, comparar, restaurar, bloqueo | Fase 11. Hoy: revisión por libro, conflictos, historial y rangos de la organización |
| 17 Seguridad y auditoría | Autenticación, roles, aislamiento, validación, registro, secretos, cifrado, respaldos, detección de operaciones sospechosas, registro de IA y agentes, reversión, retención | Base ya en REQUIEM Control (RLS, CSRF, 2FA, auditoría, límites); lo específico de la hoja (permisos finos, retención) en la Fase 11 |
| 18 Integration Engine | Gmail, Drive, Sheets, Forms, Calendar, Outlook, OneDrive, SharePoint, Teams, PostgreSQL, MySQL, SQL Server, APIs, ERP, CRM, POS | Google (Gmail/Drive/Sheets) ya existe en REQUIEM Control; el resto 🔌 requiere integración externa (credenciales de cada servicio) y se conectará con interfaz documentada, sin simularlo |
| 19 Formatos | XLSX, XLS, CSV, ODS, TSV, TXT, JSON, XML, HTML, PDF, SQL; macros y conexiones identificadas con advertencia | Fase 3: XLSX, ODS, CSV, TSV ✅; TXT, JSON, XML, HTML, SQL y PDF 🔧; XLS (formato binario antiguo): se pide guardarlo como XLSX; las macros se identifican y se avisa |
| 20 Funciones exclusivas | Voz, historial de IA, comparar versiones, recuperar datos borrados, detectar fórmulas incorrectas, explicar dependencias, apps internas, formularios, reportes, dashboards, permisos por columna, datos sensibles, validación automática, tareas programadas, aprobaciones, agentes autorizados, modelo empresarial, diccionario y linaje de datos, auditoría, real vs. proyectado, incertidumbre, simulación de decisiones | Ya hay base: detectar fórmulas incorrectas y explicar dependencias (🟡, Fase 2), recuperar datos (deshacer y papelera), auditoría; real vs. proyectado, incertidumbre y simulación existen en el Business Reality Engine de REQUIEM Control y se conectarán en la Fase 9; el resto en sus fases (6 IA, 7 BI, 10 automatización, 11 colaboración) |
| 21 Experiencia de usuario | Interfaz oscura y modular; menús incluido **Menú IA**; panel lateral de IA; adaptable a teléfono | Menú IA y panel de IA ✅ (2.32); teléfono ✅ (pruebas Pixel 7) |
| 22 Priorización | Fases 1–11 | Coincide con este plan |
| 23 Requisitos de calidad | Funciones operativas, validación, errores, persistencia, pruebas, compatibilidad, seguridad, rendimiento, diseño adaptable, accesibilidad, documentación | Se aplican a cada iteración (pytest, Vitest, Playwright con axe en escritorio y teléfono) |
| 24 Criterios de aceptación | 10 condiciones para considerar implementada una función | Son la definición de «✅ probado» del registro (sección 4) |
| 25 Definición del producto | Hojas + análisis + datos + IA + BI + simulación + automatización | Objetivo general |
| 26 Escalabilidad | Arquitectura modular, APIs internas, versionado, migraciones, extensiones, nuevos motores, agentes, proveedores de IA, formatos e idiomas | Motores separados por paquete (`sheets/calc`, `sheets/files`…), migraciones Alembic, proveedores de IA intercambiables en `app/ai_gateway.py`, textos en `i18n` |
| 27 Documentación y mantenimiento | Documentación por módulo; inventario con 7 estados; mantenimiento | Este archivo; estados del registro alineados con 27.2 (sección 4); mantenimiento abajo |
| 28 Visión | Módulos que comparten organizaciones, usuarios, roles, permisos, datos, integraciones, agentes, automatizaciones, auditoría y seguridad | La hoja usa la misma organización, rangos, permisos, auditoría y límites del plan que el resto de REQUIEM Control |

## 9. Instalación y mantenimiento (sección 27 del documento maestro)

- **Instalación:** `pip install -r requirements.txt` (incluye xlrd para los `.xls` y spylls para la ortografía); las migraciones `0019` a `0021`
  se aplican con `alembic upgrade head`. LibreOffice es opcional y solo se usa en las pruebas como verificador.
- **Variables de entorno:** `MAX_UPLOAD_BYTES` (10 MB) y `MAX_UNCOMPRESSED_BYTES` (100 MB) limitan los archivos que
  se importan; el resto usa la configuración general de REQUIEM Control.
- **Mantenimiento:** si cambia el motor de cálculo, subir `CALC_VERSION` (`app/sheets/calc/engine.py`): cada libro se
  recalcula al abrirse. Al agregar una función: registrarla, documentarla en `catalog.py`, agregar al menos un caso en
  `test_formula_functions.py` y, si es de Excel 2010 o posterior, agregarla a `FUTURE_FUNCTIONS`
  (`app/sheets/files/formulas.py`). Al habilitar una opción de menú: cambiar su fase o `READY_EARLY` en `menus.ts`,
  con su comando y sus pruebas (una prueba exige que toda opción disponible haga algo).
