# Plan de implementación y fases

## Inspección inicial

- El repositorio anfitrión contenía otro proyecto (REQUIEM CONTROL). **No se modificó**: MÉXICO VIGILA vive en
  `mexico-vigila/`, autocontenido y listo para extraerse a su propio repositorio.
- Herramientas disponibles: Python 3.13, Node 22, pandas, numpy, pypdf, Pillow, Chromium + Playwright.
- Red: registros de paquetes y GitHub accesibles; portales gubernamentales (INEGI, SESNSP, datos.gob.mx, FGR) **no**
  accesibles → se documentó y se usaron datos ficticios etiquetados.

## Fases

| Fase | Contenido | Estado |
|---|---|---|
| 1. Fundamentos | Configuración, cifrado, BD con migraciones, seguridad, catálogos | Terminada |
| 2. Reportes | Registro anónimo, evidencias, seguimiento, moderación, retención, agregados | Terminada |
| 3. Mapa y estadística | GeoJSON 32 estados, riesgo estadístico, series, filtros, ingesta SESNSP | Terminada (datos oficiales por cargar) |
| 4. Directorio | 70 instituciones, política de verificación | Terminada (verificación humana pendiente) |
| 5. Documentos | Extracción, fechas, cifras, resumen, comparación, faltantes, búsqueda | Terminada |
| 6. Verificador | Proceso de 8 pasos, fuentes, revisiones, asistente | Terminada |
| 7. Transparencia | Registros, CSV, comparación de periodos | Terminada |
| 8. Interfaz | Dashboard y módulos, móvil, accesibilidad, modo estático | Terminada |
| 9. Calidad y publicación | Pruebas, CI, documentación, revisión de secretos | Terminada (publicación pendiente de autorización) |

## Próximos pasos sugeridos

1. Verificar contactos del directorio contra sitios oficiales.
2. Cargar datos oficiales del SESNSP, población y RNPDNO; retirar la demostración (`MV_DEMO_DATA=false`).
3. Extraer y publicar el repositorio público `mexico-vigila` con la cuenta confirmada.
4. OCR (Tesseract) y limpieza de video (ffmpeg).
5. Revisión externa de seguridad y de accesibilidad con personas usuarias reales.
