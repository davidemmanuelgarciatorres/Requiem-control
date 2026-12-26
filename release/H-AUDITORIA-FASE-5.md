# H. Auditoría de la Fase 5 — Datos (REQUIEM Spreadsheet)

Fecha: 26 de diciembre de 2026 · Rama `claude/requiem-control-spec-f0630a` · Commits `a7e70e5`, `e4b2da5` y `cd23b62`.
Lo que dice «probado» se ejecutó de verdad.

## 1. Funcionalidades implementadas

| Herramienta | Qué hace |
|---|---|
| Quitar duplicados | Elige las columnas que se comparan; dice cuántas filas quitó y cuántas quedan |
| Texto en columnas | Por separador o ancho fijo, con vista previa; pregunta antes de reemplazar datos |
| Recortar espacios y Limpieza automática | Muestra qué encontró; nada cambia sin aceptarlo |
| Estadísticas de columna | Conteos, valores frecuentes, suma, promedio, mediana, mínimo y máximo |
| Consolidar | 11 funciones sobre rangos de varias hojas, por posición o por rótulos |
| Relleno rápido (Ctrl+E) | Aprende del ejemplo escrito; si no hay un patrón exacto, no escribe nada |

Detalle en `SPREADSHEET.md`, sección 2.31.

## 2. Archivos creados

14. Servidor: `cleanup.py`, `column_stats.py`, `consolidate.py`, `textcols.py` y su archivo de pruebas. Cliente:
`useDataTools.tsx`, `DataToolDialogs.tsx`, `TextToColumnsDialog.tsx`, `ConsolidateDialog.tsx`, `model/flashfill.ts`,
`model/textcols.ts` y tres archivos de pruebas.

## 3. Archivos modificados

19, entre ellos `ops.py`, `service.py`, `api/workbooks.py`, `WorkbookPage.tsx`, `commands.ts`, `menus.ts`, los dos
idiomas y la documentación. Ninguno eliminado.

## 4. Dependencias agregadas

Ninguna.

## 5. Arquitectura

Cada herramienta es una operación del motor del servidor: valida, recalcula, se deshace completa y queda en el
historial. Los cuadros solo la preparan. Las lecturas no cambian el libro.

## 6. Pruebas ejecutadas y 7. Resultados

Las suites completas se corrieron con las fases 5 y 6 juntas.

| Suite | Resultado (26 de diciembre) |
|---|---|
| pytest (servidor, completa) | **1246 pasaron**, 0 fallaron |
| Vitest (cliente, completa) | **476 pasaron** en 77 archivos |
| ruff, formato, mypy, tsc, ESLint y build | Sin errores |
| Playwright completa (escritorio y Pixel 7, con axe) | **Pendiente: en curso.** Este informe se cierra con su resultado |

Una corrida e2e anterior, solo con la Fase 5, se detuvo a medias para repetirla con las dos fases. Hasta ahí falló una
prueba, que todavía esperaba «Quitar duplicados» como «Próximamente»; ya está corregida.

## 8. Errores pendientes

Ninguno conocido en lo que está disponible.

## 9. Limitaciones

- «Transformar datos» y «Actualizar conexiones» siguen como «Próximamente»: necesitan conexiones guardadas y un editor
  de pasos.
- Relleno rápido se pide con Ctrl+E (no se propone al escribir) y llena hasta 10,000 filas.
- Consolidar escribe valores; no crea vínculos con el origen.
- Quitar duplicados no trabaja con filas ocultas ni celdas combinadas: lo dice en lugar de borrar algo que no se ve.

## 10. Próxima fase

Fase 6 — IA en la hoja (ver `I-AUDITORIA-FASE-6.md`).
