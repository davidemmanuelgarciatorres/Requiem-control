# REQUIEM Spreadsheet — documentación técnica

Última actualización: 2026-11-30 · Estado: **Fase 1 (Núcleo) terminada y probada** · Siguiente: Fase 2 (Cálculo)

Especificación principal: «Documento maestro — REQUIEM Spreadsheet, Data Intelligence & Business Automation».
El documento llegó **cortado en la sección 14.1 («Automatizaciones … Generación de re…»)**: lo que falta de la
sección 14 en adelante se pidió al propietario y no se ha inventado.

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

**Dependencias nuevas en la Fase 1: ninguna** (ni en el servidor ni en la interfaz).

## 2. Arquitectura: los 14 motores

Cada motor tiene una responsabilidad y se comunica por interfaces internas (operaciones validadas, rangos
`Rect`, valores tipados), no por detalles de implementación.

| # | Motor | Estado | Dónde vive |
|---|---|---|---|
| 1 | Spreadsheet Engine | ✅ Fase 1 | `backend/app/sheets/` (`ops.py`, `service.py`, `refs.py`, `values.py`, `styles.py`), `frontend/src/features/spreadsheet/` |
| 2 | Calculation Engine | ⏳ Fase 2 | Las fórmulas se guardan (texto que empieza con `=`) y se muestran como pendientes; no se calculan |
| 3 | Data Engine | ⏳ Fase 5 | Reutilizará `app/ingestion` |
| 4 | Visualization Engine | ⏳ Fase 4 | — |
| 5 | AI Engine | ⏳ Fase 6 | Reutilizará `app/ai_gateway.py` (requiere clave del proveedor de IA para uso real) |
| 6 | Automation Engine | ⏳ Fase 10 | Reutilizará `app/automations.py` y `app/worker.py` |
| 7 | Database Engine | ⏳ Fase 8 | — |
| 8 | Business Intelligence Engine | ⏳ Fase 7 | Reutilizará reportes y tablero |
| 9 | Simulation Engine | ⏳ Fase 9 | Reutilizará `app/reality` |
| 10 | Collaboration Engine | 🟡 Base | Revisión por libro y política de conflictos (abajo); comentarios, compartir y tiempo real en la Fase 11 |
| 11 | Security & Permissions Engine | ✅ Base | RLS por organización en las 4 tablas, permisos en el servidor, límites |
| 12 | Audit Engine | ✅ Base | Auditoría de libros + historial de cambios por revisión (`workbook_ops`) |
| 13 | Integration Engine | ⏳ | Reutilizará `app/integrations` |
| 14 | Import & Export Engine | ⏳ Fase 3 | — |

### 2.1 Modelo de datos (migración `0019_spreadsheet_core`)

| Tabla | Contenido |
|---|---|
| `workbooks` | nombre, configuración regional (`locale`, `decimal`, `dmy`, `timezone`, `calc`), revisión, papelera (`deleted_at`) |
| `workbook_sheets` | posición, nombre (único sin mayúsculas por libro), color, oculta, filas/columnas, inmovilizar, anchos/altos, ocultas, combinadas |
| `sheet_cells` | **dispersa**: solo celdas con contenido o formato; `input` (lo escrito), `value` (valor tipado) y `style` |
| `workbook_ops` | historial: lote, su inversa, usuario y revisión (única por libro) |

Las cuatro tablas tienen RLS (`organization_id = app_current_org()`) y permisos solo para `requiem_app`.

### 2.2 Operaciones (Spreadsheet Engine)

Todo cambio es un **lote de operaciones** validado (`POST /api/workbooks/{id}/ops`) que se aplica en una transacción
y devuelve su **inversa**. Deshacer = aplicar la inversa; rehacer = aplicar la inversa de esa inversa.

`set_cells` · `restore_cells` · `clear` (todo / contenido / formato) · `style` · `insert_rows` / `delete_rows` /
`insert_cols` / `delete_cols` (mueven celdas, tamaños, ocultas, combinadas e inmovilizado) · `resize` · `hide` / `unhide` ·
`merge` / `unmerge` · `freeze` · `grid_size` · `sheet_add` / `sheet_delete` / `sheet_restore` / `sheet_rename` /
`sheet_update` (color, ocultar) / `sheet_move` / `sheet_duplicate` · **`copy`** (pegar, pegado especial —valores,
formato, transpuesto—, mover con cortar, pincel de formato y rellenar; repite el patrón en múltiplos exactos como
Excel y lleva las celdas combinadas).

Al escribir, el servidor interpreta el texto como Excel: números con separadores, moneda (`$1,200.50`), porcentajes,
negativos entre paréntesis, notación científica, fechas día/mes o ISO (número de serie de Excel), horas, VERDADERO/FALSO
(español o inglés), errores (`#N/A`…) y el apóstrofo para forzar texto. Pone el formato numérico automático.

**Conflictos:** cada lote lleva la revisión que conoce el navegador. Si otra persona cambió el libro, los cambios de
celdas se combinan (gana el último) y la respuesta pide volver a leer; los cambios de estructura con revisión
vieja se rechazan (`409 workbook.conflict`) y la interfaz recarga y avisa.

**Límites (servidor):** 50,000 celdas por lote · 50,000 celdas por cambio de formato · 100,000 celdas con contenido
por borrado (para poder deshacer) · 200,000 celdas con contenido por hoja (más grande: módulo de Datos) · 200 hojas
por libro · 200 operaciones por lote · 500 libros por organización · 32,767 caracteres por celda · cuadrícula máxima
de Excel (1,048,576 × 16,384).

### 2.3 API

| Método y ruta | Permiso |
|---|---|
| `GET /api/workbooks` (`?trash=true`) | `data.read` |
| `POST /api/workbooks` · `PATCH /api/workbooks/{id}` · `POST …/duplicate` · `DELETE …` (`?permanent=true` solo desde la papelera) · `POST …/restore` | `data.write` |
| `GET /api/workbooks/{id}` · `GET …/sheets/{sid}/cells?r0&c0&r1&c1` · `GET …/history` | `data.read` |
| `POST /api/workbooks/{id}/ops` | `data.write` |

### 2.4 Interfaz (`frontend/src/features/spreadsheet/`)

| Archivo | Responsabilidad |
|---|---|
| `WorkbooksPage.tsx` | Lista de libros, papelera, crear, renombrar, duplicar, restaurar, borrar para siempre |
| `WorkbookPage.tsx` | Une estado, cuadrícula, barras, comandos, diálogos y portapapeles |
| `useWorkbook.ts` | Caché de celdas por bloques de 100×26 (nunca baja la hoja completa), cola de cambios con revisión, deshacer/rehacer, reintento sin conexión, recarga ante conflicto, pausa de la edición mientras viaja una inserción/eliminación |
| `Grid.tsx` + `layout.ts` | Cuadrícula virtualizada (solo lo visible), combinadas, desbordamiento de texto, inmovilizar con `sticky`, redimensionar y autoajustar, teclado como Excel, toque y doble toque, ARIA `grid/row/gridcell` |
| `Chrome.tsx` | Menús (14), barra de herramientas, barra de fórmulas y cuadro de nombre, pestañas, barra de estado |
| `Dialogs.tsx` | Información, historial, configuración, atajos, formato de número, confirmación, menú contextual |
| `commands.ts` + `menus.ts` | Inventario de menús con la fase de cada opción y el comando de cada opción disponible |
| `useClipboard.ts` + `model/clipboard.ts` + `model/paste.ts` | Copiar/cortar/pegar con REQUIEM, Excel y Google Sheets (TSV y tabla HTML) |
| `model/numfmt.ts`, `model/a1.ts`, `model/style.ts` | Formatos numéricos de Excel, direcciones A1, combinar formatos |

Lo que no está disponible aparece desactivado con la etiqueta «Próximamente» (la interfaz nunca muestra
números de fase; la regla la vigila una prueba).

## 3. Motor de hojas: capacidades (sección 6 del documento maestro)

| Capacidad | Estado |
|---|---|
| Libros, hojas, celdas, filas, columnas, rangos, selecciones, edición | ✅ |
| Referencias A1, rangos, columnas/filas completas (`A:A`, `3:3`) y `Hoja!B2` en el cuadro de nombre | ✅ |
| Copiar y pegar, pegado especial (valores, formato, transpuesto), cortar = mover | 🟡 fórmulas sin ajustar referencias hasta la Fase 2 |
| Formatos (fuente, tamaño, negrita, cursiva, subrayado simple/doble, tachado, colores, bordes, alineación, ajuste, sangría, formatos numéricos de Excel) | ✅ |
| Estilos de celda (galería), validaciones | ⏳ Fase 4 |
| Comentarios, notas | ⏳ Fase 11 |
| Hipervínculos | ⏳ Fase 2 |
| Fórmulas | 🟡 se guardan y se marcan como pendientes; cálculo en la Fase 2 |
| Guardado | ✅ automático por cambio, con estado visible (Guardado / Guardando / Sin conexión / Error) |
| Recuperación | ✅ deshacer/rehacer, papelera de libros, hojas eliminadas recuperables con deshacer, reintento sin conexión |
| Historial | ✅ lista de cambios por revisión (versiones restaurables: Fase 11) |
| Hojas grandes sin bloquear la interfaz | ✅ virtualización + lectura por bloques visibles |

## 4. Registro de funciones (menús)

Estados: ✅ implementada y probada · 🟡 implementada parcialmente · ⏳ pendiente (fase del plan) · ⛔ bloqueada por
dependencia externa. «unitaria (comando)» significa que la prueba comprueba que la opción ejecuta la acción
correcta, pero esa acción de la interfaz no tiene prueba de punta a punta.

Opciones en menús: 287 (contando repetidas en varios menús) · ✅ 85 · 🟡 7 · ⏳ 195

| Menú | Opción | Estado | Verificación / nota |
|---|---|---|---|
| Archivo | Nuevo libro | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Archivo | Abrir | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Archivo | Recientes | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Archivo | Importar | ⏳ Pendiente · Fase 3 (Compatibilidad) | — |
| Archivo | Guardar | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Archivo | Guardar como | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Archivo | Guardar una copia | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Archivo | Cambiar nombre | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Archivo | Exportar | ⏳ Pendiente · Fase 3 (Compatibilidad) | — |
| Archivo | Descargar | ⏳ Pendiente · Fase 3 (Compatibilidad) | — |
| Archivo | Compartir | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Archivo | Publicar | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Archivo | Imprimir | ⏳ Pendiente · Fase 3 (Compatibilidad) | — |
| Archivo | Vista previa de impresión | ⏳ Pendiente · Fase 3 (Compatibilidad) | — |
| Archivo | Información | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Archivo | Historial de cambios | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Archivo | Versiones | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Archivo | Proteger libro | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Archivo | Inspeccionar documento | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Archivo | Configuración regional y de cálculo | 🟡 Parcial | pytest (configuración regional del libro). El modo de cálculo se guarda pero no tiene efecto hasta la Fase 2. |
| Archivo | Mover a la papelera | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Archivo | Cuenta | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Archivo | Centro de ayuda | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Archivo | Salir a mis libros | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Inicio | Cortar | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Inicio | Copiar | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Inicio | Pegar | 🟡 Parcial | e2e (escritorio y teléfono) + pytest. Las fórmulas se pegan tal cual: ajustar referencias relativas llega con el motor de cálculo (Fase 2). |
| Inicio | Pegar solo valores | 🟡 Parcial | pytest + unitaria. Una celda con fórmula no tiene valor hasta la Fase 2, así que se pega vacía. |
| Inicio | Pegar solo formato | ✅ Implementada | pytest + unitaria |
| Inicio | Pegar transpuesto | 🟡 Parcial | pytest + unitaria. Fórmulas tal cual hasta la Fase 2. |
| Inicio | Copiar formato (pincel) | ✅ Implementada | pytest + unitaria |
| Inicio | Negrita | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Inicio | Cursiva | ✅ Implementada | pytest + unitaria |
| Inicio | Subrayado | ✅ Implementada | pytest + unitaria |
| Inicio | Doble subrayado | ✅ Implementada | pytest + unitaria |
| Inicio | Tachado | ✅ Implementada | pytest + unitaria |
| Inicio | Subíndice | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Inicio | Superíndice | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Inicio | Alinear a la izquierda | ✅ Implementada | pytest + unitaria |
| Inicio | Centrar | ✅ Implementada | pytest + unitaria |
| Inicio | Alinear a la derecha | ✅ Implementada | pytest + unitaria |
| Inicio | Alinear arriba | ✅ Implementada | pytest + unitaria |
| Inicio | Alinear en medio | ✅ Implementada | pytest + unitaria |
| Inicio | Alinear abajo | ✅ Implementada | pytest + unitaria |
| Inicio | Ajustar texto | ✅ Implementada | pytest + unitaria |
| Inicio | Orientación del texto | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Inicio | Reducir hasta ajustar | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Inicio | Aumentar sangría | ✅ Implementada | pytest + unitaria |
| Inicio | Disminuir sangría | ✅ Implementada | pytest + unitaria |
| Inicio | Combinar celdas | ✅ Implementada | pytest + unitaria |
| Inicio | Separar celdas | ✅ Implementada | pytest + unitaria |
| Inicio | Aumentar decimales | ✅ Implementada | pytest + unitaria |
| Inicio | Disminuir decimales | ✅ Implementada | pytest + unitaria |
| Inicio | Estilos de celda | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Inicio | Formato condicional | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Inicio | Dar formato como tabla | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Inicio | Insertar celdas | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Inicio | Insertar fila arriba | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Inicio | Insertar fila abajo | ✅ Implementada | pytest + unitaria |
| Inicio | Insertar columna a la izquierda | ✅ Implementada | pytest + unitaria |
| Inicio | Insertar columna a la derecha | ✅ Implementada | pytest + unitaria |
| Inicio | Eliminar celdas | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Inicio | Eliminar filas | ✅ Implementada | pytest + unitaria |
| Inicio | Eliminar columnas | ✅ Implementada | pytest + unitaria |
| Inicio | Alto de fila… | ✅ Implementada | pytest + unitaria |
| Inicio | Ancho de columna… | ✅ Implementada | pytest + unitaria |
| Inicio | Ocultar filas | ✅ Implementada | pytest + unitaria |
| Inicio | Mostrar filas | ✅ Implementada | pytest + unitaria |
| Inicio | Ocultar columnas | ✅ Implementada | pytest + unitaria |
| Inicio | Mostrar columnas | ✅ Implementada | pytest + unitaria |
| Inicio | Autosuma | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Inicio | Relleno rápido | ⏳ Pendiente · Fase 5 (Datos) | — |
| Inicio | Buscar | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Inicio | Reemplazar | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Inicio | Ordenar | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Inicio | Filtrar | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Inicio | Rellenar hacia abajo | 🟡 Parcial | pytest + unitaria. Fórmulas tal cual hasta la Fase 2. |
| Inicio | Rellenar hacia la derecha | 🟡 Parcial | pytest + unitaria. Fórmulas tal cual hasta la Fase 2. |
| Inicio | Ir a… | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Inicio | Ir a especial | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Inicio | Seleccionar objetos | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Inicio | Borrar todo | ✅ Implementada | pytest + unitaria |
| Inicio | Borrar contenido | ✅ Implementada | pytest + unitaria |
| Inicio | Borrar formato | ✅ Implementada | pytest + unitaria |
| Insertar | Nueva hoja | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Insertar | Insertar fila arriba | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Insertar | Insertar columna a la izquierda | ✅ Implementada | pytest + unitaria |
| Insertar | Tabla | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Insertar | Tabla dinámica | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Insertar | Gráfico | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Insertar | Gráfico dinámico | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Insertar | Imagen | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Insertar | Imagen en celda | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Insertar | Imagen sobre celdas | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Insertar | Formas | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Insertar | Íconos | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Insertar | Dibujo | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Insertar | Diagrama | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Insertar | Cuadro de texto | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Insertar | Hipervínculo | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Insertar | Comentario | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Insertar | Nota | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Insertar | Casilla de verificación | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Insertar | Lista desplegable | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Insertar | Función | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Insertar | Función con nombre | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Insertar | Formulario | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Insertar | Símbolo | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Insertar | Ecuación | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Insertar | Encabezado | ⏳ Pendiente · Fase 3 (Compatibilidad) | — |
| Insertar | Pie de página | ⏳ Pendiente · Fase 3 (Compatibilidad) | — |
| Insertar | Chips inteligentes | ⏳ Pendiente · Fase 8 (Bases de datos) | — |
| Insertar | Elementos interactivos | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Diseño de página | Temas | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Diseño de página | Colores | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Diseño de página | Fuentes | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Diseño de página | Efectos | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Diseño de página | Márgenes | ⏳ Pendiente · Fase 3 (Compatibilidad) | — |
| Diseño de página | Orientación de página | ⏳ Pendiente · Fase 3 (Compatibilidad) | — |
| Diseño de página | Tamaño de papel | ⏳ Pendiente · Fase 3 (Compatibilidad) | — |
| Diseño de página | Área de impresión | ⏳ Pendiente · Fase 3 (Compatibilidad) | — |
| Diseño de página | Saltos de página | ⏳ Pendiente · Fase 3 (Compatibilidad) | — |
| Diseño de página | Escala | ⏳ Pendiente · Fase 3 (Compatibilidad) | — |
| Diseño de página | Ajustar a página | ⏳ Pendiente · Fase 3 (Compatibilidad) | — |
| Diseño de página | Fondo | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Diseño de página | Líneas de cuadrícula | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Diseño de página | Encabezados de filas y columnas | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Diseño de página | Alinear objetos | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Diseño de página | Agrupar objetos | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Diseño de página | Desagrupar objetos | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Diseño de página | Panel de selección | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Fórmulas | Insertar función | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Fórmulas | Biblioteca de funciones | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Fórmulas | Usadas recientemente | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Fórmulas | Financieras | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Fórmulas | Lógicas | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Fórmulas | Texto | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Fórmulas | Fecha y hora | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Fórmulas | Búsqueda y referencia | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Fórmulas | Matemáticas | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Fórmulas | Estadísticas | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Fórmulas | Ingeniería | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Fórmulas | Información | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Fórmulas | Bases de datos | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Fórmulas | Administrador de nombres | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Fórmulas | Definir nombre | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Fórmulas | Referencia absoluta | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Fórmulas | Referencia relativa | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Fórmulas | Referencia mixta | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Fórmulas | Rastrear precedentes | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Fórmulas | Rastrear dependientes | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Fórmulas | Evaluar fórmula | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Fórmulas | Comprobar errores | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Fórmulas | Mostrar fórmulas | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Fórmulas | Ventana de inspección | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Fórmulas | Calcular ahora | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Fórmulas | Calcular hoja | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Fórmulas | Cálculo automático | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Fórmulas | Cálculo manual | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Datos | Obtener datos | ⏳ Pendiente · Fase 3 (Compatibilidad) | — |
| Datos | Importar datos | ⏳ Pendiente · Fase 3 (Compatibilidad) | — |
| Datos | Transformar datos | ⏳ Pendiente · Fase 5 (Datos) | — |
| Datos | Actualizar conexiones | ⏳ Pendiente · Fase 5 (Datos) | — |
| Datos | Ordenar | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Datos | Filtrar | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Datos | Filtro avanzado | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Datos | Vistas de filtro | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Datos | Segmentaciones | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Datos | Validación de datos | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Datos | Lista desplegable | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Datos | Quitar duplicados | ⏳ Pendiente · Fase 5 (Datos) | — |
| Datos | Recortar espacios | ⏳ Pendiente · Fase 5 (Datos) | — |
| Datos | Dividir texto en columnas | ⏳ Pendiente · Fase 5 (Datos) | — |
| Datos | Texto en columnas | ⏳ Pendiente · Fase 5 (Datos) | — |
| Datos | Consolidar | ⏳ Pendiente · Fase 5 (Datos) | — |
| Datos | Agrupar | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Datos | Desagrupar | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Datos | Subtotales | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Datos | Relaciones | ⏳ Pendiente · Fase 8 (Bases de datos) | — |
| Datos | Administrar conexiones | ⏳ Pendiente · Fase 8 (Bases de datos) | — |
| Datos | Consultas | ⏳ Pendiente · Fase 8 (Bases de datos) | — |
| Datos | Modelo de datos | ⏳ Pendiente · Fase 8 (Bases de datos) | — |
| Datos | Análisis de hipótesis | ⏳ Pendiente · Fase 9 (Simulaciones) | — |
| Datos | Búsqueda de objetivo | ⏳ Pendiente · Fase 9 (Simulaciones) | — |
| Datos | Escenarios | ⏳ Pendiente · Fase 9 (Simulaciones) | — |
| Datos | Tablas de datos | ⏳ Pendiente · Fase 9 (Simulaciones) | — |
| Datos | Pronóstico | ⏳ Pendiente · Fase 9 (Simulaciones) | — |
| Datos | Estadísticas de columna | ⏳ Pendiente · Fase 5 (Datos) | — |
| Datos | Limpieza automática | ⏳ Pendiente · Fase 5 (Datos) | — |
| Revisar | Ortografía | ⏳ Pendiente · Fase 6 (IA) | — |
| Revisar | Diccionario | ⏳ Pendiente · Fase 6 (IA) | — |
| Revisar | Sinónimos | ⏳ Pendiente · Fase 6 (IA) | — |
| Revisar | Comprobar accesibilidad | ⏳ Pendiente · Fase 4 (Análisis) | — |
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
| Vista | Vista normal | ⏳ Pendiente · Fase 3 (Compatibilidad) | — |
| Vista | Vista de impresión | ⏳ Pendiente · Fase 3 (Compatibilidad) | — |
| Vista | Vista previa de saltos de página | ⏳ Pendiente · Fase 3 (Compatibilidad) | — |
| Vista | Vistas personalizadas | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Vista | Acercar | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Vista | Alejar | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Vista | Zoom al 100 % | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Vista | Zoom a la selección | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Vista | Pantalla completa | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Vista | Barra de fórmulas | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Vista | Líneas de cuadrícula | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Vista | Encabezados de filas y columnas | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Vista | Mostrar fórmulas | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Vista | Mostrar notas | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Vista | Mostrar comentarios | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Vista | Inmovilizar hasta la celda activa | ✅ Implementada | pytest + unitaria |
| Vista | Inmovilizar fila superior | ✅ Implementada | pytest + unitaria |
| Vista | Inmovilizar primera columna | ✅ Implementada | pytest + unitaria |
| Vista | Movilizar paneles | ✅ Implementada | pytest + unitaria |
| Vista | Dividir ventana | ⏳ Pendiente · Fase 4 (Análisis) | — |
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
| Desarrollador | Importar XML | ⏳ Pendiente · Fase 3 (Compatibilidad) | — |
| Desarrollador | Exportar XML | ⏳ Pendiente · Fase 3 (Compatibilidad) | — |
| Desarrollador | Complementos | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Formato | Temas | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Formato | Formato de número | ✅ Implementada | pytest + unitaria |
| Formato | Negrita | ✅ Implementada | e2e (escritorio y teléfono) + pytest |
| Formato | Cursiva | ✅ Implementada | pytest + unitaria |
| Formato | Subrayado | ✅ Implementada | pytest + unitaria |
| Formato | Tachado | ✅ Implementada | pytest + unitaria |
| Formato | Alinear a la izquierda | ✅ Implementada | pytest + unitaria |
| Formato | Centrar | ✅ Implementada | pytest + unitaria |
| Formato | Alinear a la derecha | ✅ Implementada | pytest + unitaria |
| Formato | Ajustar texto | ✅ Implementada | pytest + unitaria |
| Formato | Orientación del texto | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Formato | Combinar celdas | ✅ Implementada | pytest + unitaria |
| Formato | Separar celdas | ✅ Implementada | pytest + unitaria |
| Formato | Formato condicional | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Formato | Colores alternos | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Formato | Borrar formato | ✅ Implementada | pytest + unitaria |
| Herramientas | Ortografía | ⏳ Pendiente · Fase 6 (IA) | — |
| Herramientas | Notificaciones | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Herramientas | Proteger hoja | ⏳ Pendiente · Fase 11 (Colaboración y seguridad) | — |
| Herramientas | Comprobar accesibilidad | ⏳ Pendiente · Fase 4 (Análisis) | — |
| Herramientas | Configuración regional y de cálculo | 🟡 Parcial | pytest (configuración regional del libro). El modo de cálculo se guarda pero no tiene efecto hasta la Fase 2. |
| Extensiones | Complementos | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Extensiones | Ejecutar macro | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Extensiones | Administrar scripts | ⏳ Pendiente · Fase 10 (Automatización) | — |
| Ayuda | Centro de ayuda | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Ayuda | Atajos de teclado | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |
| Ayuda | Lista de funciones | ⏳ Pendiente · Fase 2 (Cálculo) | — |
| Ayuda | Reportar un problema | ✅ Implementada | unitaria (comando); sin prueba de punta a punta |

### Funciones de cálculo

Ninguna función de hoja de cálculo (SUMA, BUSCARV, etc.) está implementada todavía: es la Fase 2. Hasta entonces
las fórmulas se guardan tal cual, se muestran subrayadas como pendientes y la celda no tiene valor.

### Bloqueadas por dependencia externa

| Función | Qué falta |
|---|---|
| IA real dentro de la hoja (Fase 6) | Clave de un proveedor de IA configurada en el servidor (REQUIEM ya tiene la integración; sin clave no se llama a ningún modelo) |
| Importar desde Google Sheets a un libro | Cliente OAuth de Google configurado (la integración existe en REQUIEM) |

## 5. Pruebas

| Tipo | Archivo | Qué cubre |
|---|---|---|
| pytest | `backend/tests/test_spreadsheet.py` (19) | Ciclo de vida, papelera, aislamiento entre organizaciones, Observador sin edición; valores tipados y formatos automáticos; deshacer/rehacer exactos; formatos, combinadas y borrado reversibles; insertar/eliminar filas y columnas con deshacer exacto; hojas; ediciones paralelas y conflictos; límites; operaciones inválidas sin cambios; copiar/pegar/valores/formato/transpuesto/mover/rellenar con deshacer exacto; ida y vuelta de valores a texto |
| Vitest | `model/model.test.ts`, `model/paste.test.ts`, `commands.test.ts`, `WorkbookPage.test.tsx` | Direcciones A1, formatos numéricos, portapapeles TSV/HTML; pegado externo y vista inmediata; **toda opción disponible ejecuta algo** y tiene texto en es/en; operaciones exactas; escribir en una celda envía un lote y muestra el valor del servidor; opciones pendientes desactivadas; Observador solo lectura; lista y creación de libros |
| Playwright | `frontend/e2e/spreadsheet.spec.ts` (escritorio y Pixel 7) | Crear libro, escribir moneda y porcentaje, negrita, insertar fila y deshacer, copiar y pegar con el teclado, estadísticas, opciones «Próximamente», hojas, recargar y que todo siga; renombrar, duplicar, papelera y restaurar; sin desborde horizontal, sin errores de consola y **sin violaciones graves de axe** |
| Auditoría | `frontend/e2e/audit.spec.ts` | `/sheets` incluida en la revisión de todas las pantallas |

## 6. Limitaciones conocidas (Fase 1)

- Las fórmulas no se calculan (Fase 2). Al copiar o rellenar, se copian sin ajustar referencias.
- Al insertar o eliminar filas/columnas, las fórmulas que apuntan a celdas movidas no se ajustan (Fase 2).
- Las estadísticas de la barra de estado se calculan con lo cargado; con selecciones muy grandes (más de 40 bloques)
  no se muestran en vez de mostrar un dato incompleto.
- Autoajustar ancho/alto lee hasta ~900,000 celdas de la columna o fila; el alto con texto ajustado es una estimación.
- Una celda combinada que cruza la línea de inmovilizar se dibuja partida (Excel también la muestra así).
- Dos ventanas con el mismo libro no se actualizan en tiempo real: la otra ventana ve los cambios al recargar o al
  detectar un conflicto (tiempo real: Fase 11).
- Las vistas (zoom, líneas de cuadrícula, encabezados, barra de fórmulas) no se guardan entre visitas.
- En la demostración sin servidor el módulo muestra «disponible en la versión con servidor».

## 7. Próxima fase: Fase 2 — Cálculo

Parser de fórmulas (español e inglés, separador `;` o `,` según la configuración regional), evaluador en el
servidor, grafo de dependencias con recálculo incremental, referencias relativas/absolutas/mixtas, entre hojas,
detección de ciclos y errores de Excel, y ajuste de referencias al copiar, rellenar, insertar y eliminar. Primeras
familias de funciones con pruebas por función: matemáticas, lógicas, texto, fecha y hora, búsqueda y estadísticas.
