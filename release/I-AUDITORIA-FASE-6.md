# I. Auditoría de la Fase 6 — IA en la hoja (REQUIEM Spreadsheet)

Fecha: 26 de diciembre de 2026 · Rama `claude/requiem-control-spec-f0630a` · Desde `3746b71`.
Lo que dice «probado» se ejecutó de verdad.

**Lo más importante:** la IA de la hoja funciona hoy con reglas propias, sin costo. Está preparada para usar un modelo
(Gemini o Claude), pero **no se ha probado con uno real**, porque falta la clave del proveedor en el servidor. La página
siempre dice con qué contestó.

## 1. Funcionalidades implementadas

| Función | Qué hace |
|---|---|
| Preguntar | «¿Cuánto vendió Norte en marzo?» → la fórmula y su resultado. Si no entiende, lo dice y da ejemplos |
| Fórmula | Una celda o una columna completa («venta menos costo») |
| Analizar | Tendencia, mayores y menores, valores raros, relaciones y problemas en los datos |
| Limpiar | Espacios, números como texto, nombres repetidos con otra forma y filas duplicadas; se elige qué aplicar |
| Informe | Hoja nueva con indicadores, tablas y gráficos que siguen a los datos |
| Explicar | Una fórmula, un error, un valor o un rango |
| Cambios hechos por IA | Quién pidió, quién autorizó y qué pasó con cada propuesta |
| Ortografía | Español de México e inglés, palabra por palabra, sin enviar nada fuera |

Detalle en `SPREADSHEET.md`, sección 2.32.

## 2. Archivos creados

Servidor: `app/sheets/ai/` (9 archivos), `spelling.py`, los diccionarios con sus licencias, la migración `0032` y dos
archivos de pruebas. Cliente: `useAI.tsx`, `AIPanel.tsx`, `SpellingDialog.tsx`, `model/ai.ts`, `model/spelling.ts` y sus
pruebas; `e2e/spreadsheet-ai.spec.ts`.

## 3. Archivos modificados

`api/workbooks.py`, `models.py`, `WorkbookPage.tsx`, `useWorkbook.ts`, `Chrome.tsx`, `Dialogs.tsx`, `commands.ts`,
`menus.ts`, `api.ts`, los dos idiomas, los estilos y la documentación. Ninguno eliminado.

## 4. Dependencias agregadas

Una, gratuita: `spylls` 0.1.7 (MPL 2.0) para leer los diccionarios. Los diccionarios son de LibreOffice (español, usado
bajo MPL) y SCOWL (inglés, MIT/BSD). Ningún servicio de pago.

## 5. Arquitectura

- La IA **nunca escribe por su cuenta**: guarda una propuesta y una persona con permiso de edición la acepta. Entonces
  pasa por el mismo motor que cualquier cambio, con deshacer.
- Si el libro cambió después de la propuesta, se rechaza y hay que pedirla otra vez.
- El modelo no recibe filas: recibe nombres de columnas y resúmenes ya calculados, que pueden incluir nombres de grupos
  (por ejemplo, el cliente con más ventas). La lista de valores de una columna solo se envía con permiso expreso.
- Las fórmulas del modelo se revisan y las calcula la hoja. Las frases con cifras que no están en los datos se quitan.
- El límite del plan, los permisos y la separación entre empresas se revisan en el servidor.

## 6. Pruebas ejecutadas y 7. Resultados

| Suite | Resultado (26 y 27 de diciembre) |
|---|---|
| pytest (servidor, completa) | **1246 pasaron**, 0 fallaron |
| Vitest (cliente, completa) | **477 pasaron** en 77 archivos |
| ruff, formato, mypy, tsc, ESLint y build | Sin errores |
| Playwright de la fase (`spreadsheet-ai.spec.ts`) | **6 de 6 pasaron** en escritorio y Pixel 7 |
| Playwright completa (220 pruebas, escritorio y Pixel 7, con axe) | **216 pasaron, 3 fallaron**, 1 omitida a propósito (recorrido con teclado, solo escritorio) |
| Repetición después de corregir: acceso (12) y herramientas de datos (12) | **24 de 24 pasaron**, incluidas las 3 que habían fallado |

Qué pasó con las 3 fallas:

- **Cerrar sesión (1): era un error real de la app y se corrigió.** La página pública aparecía un momento antes del
  acceso y se perdía lo que ya se había escrito. Con el equipo lento falló 6 de 12 veces; corregido, pasó 12 de 12.
  Quedó una prueba automática.
- **Texto en columnas (2, la misma en escritorio y teléfono): era la prueba.** Buscaba un nombre que ahora coincide con
  dos opciones de menú.

La suite Playwright completa no se repitió después de estas correcciones; se repitieron las pruebas afectadas.

## 8. Errores pendientes

Ninguno conocido en lo que está disponible.

## 9. Limitaciones

- Sin prueba con un modelo real (falta la clave). Las pruebas usan un modelo simulado.
- Las reglas no entienden periodos («enero a marzo»), exclusiones («sin Acme»), «top 3» ni crecimiento: lo dicen.
- Ortografía revisa una hoja a la vez y no revisa gramática.
- «Diccionario» y «Sinónimos» siguen como «Próximamente»: falta una fuente en español que se pueda incluir legalmente.

## 10. Próxima fase

Fase 7 — Inteligencia de negocios. Después: 8 Bases de datos, 9 Simulaciones, 10 Automatización y agentes, 11
Colaboración y seguridad.
