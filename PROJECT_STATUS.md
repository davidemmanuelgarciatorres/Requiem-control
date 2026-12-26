# PROJECT_STATUS — REQUIEM CONTROL

Última actualización: 2026-12-26 · Estado: **candidata a lanzamiento público** (misión de lanzamiento de cuatro días terminada; reportes en `release/` A–F). **No está publicada:** falta contratar servidor y dominio, correo SMTP y la revisión legal. REQUIEM Spreadsheet: Fases 1 a 6 de 11 terminadas; sigue la Fase 7 (Inteligencia de negocios)

## 🚀 Misión de lanzamiento público (2026-12-21)
Auditoría, recorrido principal, seguridad y candidata a lanzamiento. Todo lo hecho, lo probado y lo que falta está en:

| Documento | Contenido |
|---|---|
| `release/A-REPORTE-DE-LANZAMIENTO.md` | Qué se hizo, pruebas ejecutadas con sus resultados reales, correcciones encontradas |
| `release/B-INVENTARIO-DE-FUNCIONES.md` | Cada función con su clase (A crítica · B importante · C preservada como «Próximamente» · D insegura) y su estado real |
| `release/C-REPORTE-DE-SEGURIDAD.md` | Controles, hallazgos corregidos y verificación con el despliegue de producción |
| `release/D-REPORTE-DE-DESPLIEGUE.md` | Arquitectura, verificación del despliegue de producción en local, pasos para publicar (sin secretos) |
| `release/E-HOJA-DE-RUTA.md` | Lo que sigue después del lanzamiento |
| `release/F-LISTA-DE-LANZAMIENTO.md` | Verificado y listo · listo con limitaciones · requiere revisión humana · debe corregirse antes de abrir al público |

Correcciones de la misión: un 500 poco frecuente al registrarse; XML de archivos con `defusedxml`; capacidades públicas solo
sí/no; el script del tema estaba bloqueado por la CSP de producción (ahora es un archivo, con una prueba que lo exige);
el aviso y la guía ya no piden confirmar el correo si el servidor no puede enviarlo; el panel ya no muestra «−$0» ni un texto
que no corresponde después de importar; las cifras del panel caben en un teléfono; en las hojas, un aviso ya no se pierde
si llega justo cuando vence el anterior y un cuadro ya no se queda «ocupado» si el libro cambió en otra ventana.

## ✅ Implementado y probado

### REQUIEM Spreadsheet — Fases 1 (núcleo), 2 (cálculo), 3 (compatibilidad) y 4 (análisis) (detalle y registro de funciones en SPREADSHEET.md)
| Funcionalidad | Cómo se verificó |
|---|---|
| Libros con papelera, hojas (agregar, renombrar, duplicar, mover, ocultar, color, eliminar), celdas dispersas en PostgreSQL con RLS; la hoja nunca se baja completa (bloques visibles) | pytest (incluye aislamiento entre organizaciones y Observador sin edición) + e2e escritorio y Pixel 7 |
| Escribir como en Excel: números, moneda, %, fechas, horas, lógicos y errores con formato automático | pytest + unitarias + e2e |
| Fórmulas calculadas en el servidor: 191 funciones de Excel en español e inglés (187 completas, 4 parciales documentadas), referencias a tablas (`Tabla1[Monto]`, `[@Monto]`), referencias relativas/absolutas/mixtas y entre hojas, errores de Excel, recálculo incremental por dependencias, volátiles, modo manual y F9, ciclos detectados | pytest (al menos un caso por función, 408 en total) + e2e |
| Las fórmulas se ajustan al copiar, pegar, rellenar, cortar, insertar/eliminar filas y columnas, renombrar o eliminar hojas, y deshacer las devuelve exactas | pytest |
| Ayuda al escribir: sugerencias de funciones, sintaxis, F4, «Insertar función», Autosuma, mostrar fórmulas, comprobar errores, precedentes y dependientes (lista, sin flechas) | unitarias + e2e escritorio y Pixel 7 con axe |
| Formato completo de celda, bordes, combinar, insertar/eliminar/ocultar/redimensionar filas y columnas, inmovilizar, deshacer/rehacer exactos, historial por revisión, conflictos entre ventanas | pytest + unitarias + e2e |
| Copiar/cortar/pegar con REQUIEM, Excel y Google Sheets; pegado especial (con fórmulas: valores calculados o referencias ajustadas); pincel de formato; rellenar | pytest + unitarias + e2e (teclado real) |
| Importar XLSX (y XLSM sin macros), XLS 97-2003 (valores y formato), ODS, XML de Excel 2003, páginas web con tablas, CSV y TSV a un libro nuevo o **al libro abierto** (como hojas nuevas o en la celda seleccionada, con deshacer; un «.xls» se lee según lo que realmente contiene) con informe de lo que no se conservó y comparación de cada fórmula con el resultado guardado; descargar el libro como XLSX, ODS o XML de Excel 2003 y una hoja como CSV/TSV/TXT (protegido contra inyección), JSON con tipos, HTML o SQL | pytest (incluye LibreOffice como verificador independiente y el SQL ejecutado en SQLite y PostgreSQL) + unitarias + e2e escritorio y Pixel 7 con descarga real y reimportación |
| Nombres definidos del libro y de hoja: Administrador de nombres, «Definir nombre», cuadro de nombres (ir a un nombre o definirlo como en Excel), sugerencias al escribir; recálculo de quien los usa, ajuste al insertar/eliminar filas y columnas, renombrar o eliminar hojas y cortar/pegar; renombrar cambia el nombre en las fórmulas; deshacer exacto; viajan en XLSX y ODS | pytest (incluye LibreOffice) + unitarias + e2e escritorio y Pixel 7 con axe |
| Configuración de página por hoja (orientación, papel, márgenes, escala o ajuste, área de impresión, títulos, encabezado y pie con códigos, saltos), vista previa con las páginas reales, imprimir y PDF desde el navegador, vista de saltos de página; viaja en XLSX | pytest (incluye LibreOffice) + unitarias (paginación) + e2e escritorio y Pixel 7 con el PDF real del navegador |
| Buscar y reemplazar (Ctrl+F / Ctrl+H): en el servidor, en la hoja, la selección o todo el libro; comodines de Excel (`?`, `*`, `~`) sin patrones lentos; en fórmulas o en valores con su formato; mayúsculas, toda la celda, por filas o columnas; «Buscar todos»; reemplazar uno o todos con deshacer, recálculo y sin dejar fórmulas rotas | pytest (18, incluye aislamiento entre organizaciones y Observador que busca pero no reemplaza) + unitarias + e2e escritorio y Pixel 7 con axe |
| Ordenar (Datos, Inicio y menú contextual): de A a Z / de Z a A con una celda (ordena el bloque de datos que la rodea y adivina los encabezados como Excel) o con un rango (avisa si hay datos al lado), y el diálogo «Ordenar» con hasta 64 niveles por valores, color de celda o de fuente y listas personalizadas (días, meses o propias), distinguir mayúsculas y de izquierda a derecha; orden de Excel (números, texto, lógicos, errores, vacías al final; ñ en español), estable, las fórmulas viajan con su fila, filas ocultas en su lugar, deshacer exacto | pytest (19) + unitarias + e2e escritorio y Pixel 7 con axe |
| Filtrar (Ctrl+Shift+L; Datos, Inicio y menú contextual), «Borrar filtro» y «Volver a aplicar»: un filtro por hoja con un botón en cada título (Alt+↓) que ordena la columna y filtra por valores (buscador, vacías, cuántas veces aparece cada uno), por condición (texto con comodines, número, fecha, entre, Y/O, 10 mejores, promedio, periodos respecto a hoy en la zona del libro) o por color; varias columnas; filas ocultas por el filtro aparte de las ocultas a mano; «X de Y registros» y estadísticas sin lo oculto; borrar, dar formato y eliminar filas solo en lo visible (como Excel); deshacer exacto; **viaja en XLSX y ODS** (importar con los criterios de Excel o las condiciones de LibreOffice y las filas ocultas repartidas entre el filtro y las ocultas a mano; exportar como lo guarda cada uno; comprobado con LibreOffice en ambos formatos) | pytest (41 + 7 de XLSX y ODS, incluye aislamiento entre organizaciones y Observador) + unitarias + e2e escritorio y Pixel 7 con axe |
| Validación de datos (Datos → Validación de datos, lista desplegable, rodear con un círculo datos no válidos y borrar los círculos), como Excel: cualquier valor, entero, decimal, lista (escrita o de una fila o columna), fecha, hora, longitud del texto o fórmula personalizada, con mensaje de entrada y aviso de error (detener, advertencia o información); **el servidor revisa lo que se escribe** (pegar, rellenar e importar no, como Excel); fórmulas relativas escritas desde la celda activa; las reglas viajan con sus celdas al insertar, eliminar, copiar, rellenar y mover, y «Borrar todo» las quita; deshacer exacto; **viaja en XLSX y ODS** (también las listas de Excel 2010+ que leen otra hoja y el sistema de fechas 1904; comprobado con LibreOffice en ambos formatos) | pytest (24 + 9 de XLSX y ODS, incluye aislamiento entre organizaciones y Observador) + unitarias + e2e escritorio y Pixel 7 con axe |
| Formato condicional (Inicio → Formato condicional), como Excel: resaltar reglas de celdas (mayor que, entre, texto, fechas, duplicados…), superiores e inferiores, promedio (y desviaciones estándar), fórmula, escalas de 2 y 3 colores, barras de datos y 20 conjuntos de iconos; prioridad y «Detener si es verdad»; reglas rápidas con los formatos predefinidos, galerías, cuadro «Nueva regla» y administrador de reglas; **el servidor calcula cómo se ve cada bloque** (formato, barra e icono); las reglas viajan con sus celdas al insertar, eliminar, copiar, rellenar, mover y renombrar, con deshacer exacto; **viaja en XLSX (con la extensión de Excel 2010+) y ODS** (también las condiciones de ODF 1.2; comprobado con LibreOffice en ambos formatos, con lo que LibreOffice no conserva documentado) | pytest (32 + 8 de XLSX y ODS, incluye aislamiento entre organizaciones y Observador) + unitarias + e2e escritorio y Pixel 7 con axe |
| Insertar y eliminar celdas (Inicio, menú de la celda, Ctrl++ y Ctrl+-), como Excel: desplazar hacia abajo, arriba, la derecha o la izquierda, o filas y columnas completas (sin preguntar si están seleccionadas completas); propone la dirección según la selección; **solo se mueven las celdas de esa franja** y las fórmulas de todas las hojas, los nombres, las combinaciones, el filtro, la validación y el formato condicional las siguen; partir una combinación o el filtro se rechaza; deshacer exacto | pytest (4 + unitarias del ajuste de fórmulas) + unitarias + e2e escritorio y Pixel 7 con axe |
| Subíndice y superíndice (toda la celda), orientación del texto (diálogo con las opciones de Excel y otro ángulo de -90° a 90°, con vista previa; texto vertical) y «Reducir hasta ajustar», en la cuadrícula y al imprimir; alineación «General» del texto girado según el ángulo, como Excel; viajan en XLSX, ODS, XML de Excel 2003, HTML y `.xls` | pytest (14, con LibreOffice en ambos sentidos) + unitarias + e2e escritorio y Pixel 7 con axe |
| Tablas con formato (con sus segmentaciones, en la hoja y en XLSX): «Insertar › Tabla» y «Dar formato como tabla» con la galería de los 60 estilos de Excel (generados desde el estándar ECMA-376), dibujados en la cuadrícula —con una regla de contraste para el fondo oscuro— y con sus colores exactos al imprimir; menú «Diseño de tabla» (nombre, cambiar tamaño, opciones de estilo como casillas, convertir en rango conservando el aspecto como formato de las celdas, como Excel); fila de totales con la lista de funciones de Excel (flecha y Alt+↓); en el servidor, nombres de tabla y de columna como Excel, la tabla sigue a sus celdas al insertar, eliminar, cortar y duplicar, con deshacer exacto, y las referencias estructuradas (`Tabla1[Monto]`, `[@Monto]`, `#Totales`…) siguen a la tabla al crecer, renombrarse o convertirse en rango, con SUBTOTALES; las tablas viajan en los XLSX, al importar y al descargar (estilo, totales, referencias como las guarda Excel, «esta fila» como `[@Monto]`, nombres repetidos renombrados, tema de Office 2013), y en ODS, XML de Excel 2003 y HTML salen con su aspecto (en ODS también con su nombre, que LibreOffice vuelve tabla al guardar en XLSX); cada tabla tiene su propio filtro con botones en sus encabezados (mismos criterios y ventana que el de la hoja, SUBTOTALES y bandas que saltan lo filtrado, Datos → Filtrar y «Botón de filtro» ponen o quitan sus botones, con deshacer) y en XLSX, comprobado con LibreOffice | pytest (23 de tablas, 9 de tablas en archivos y 10 del filtro de las tablas, cuatro con LibreOffice, más casos en el lector y el cálculo de fórmulas) + Vitest (estilos, galería, cuadros, menú, filtro de tablas) + e2e escritorio y Pixel 7 |
| Filtro avanzado (Datos → Filtro avanzado), como Excel: rango de criterios con títulos (filas = «o», celdas de una fila = «y»; texto = «comienza con», `="=x"` exacto, operadores, comodines, criterios calculados con fórmula), filtrar en el mismo lugar (sin botones, «X de Y registros», volver a aplicar, borrar, se mueve con filas y columnas, criterios en otra hoja) o copiar a otro lugar (valores y formato, columnas elegidas, pide confirmar antes de reemplazar), solo registros únicos; viaja en XLSX (nombres `_xlnm._FilterDatabase` y `_xlnm.Criteria`, como Excel) y ODS (rango de criterios, como LibreOffice) | pytest (15, incluye LibreOffice en ambos sentidos) + unitarias + e2e escritorio y Pixel 7 con axe |
| Estilos de celda (Inicio → Estilos de celda), como Excel: los 47 estilos integrados en sus cinco grupos (Bueno, malo y neutral; Datos y modelo; Títulos y encabezados; temáticos con los seis énfasis; formato de número), cada uno cambia solo las partes que incluye (Bueno conserva el formato de número), «Normal» deja la celda sin formato, la galería marca el estilo de la celda activa, deshacer exacto; en la hoja oscura el texto sin relleno se aclara para leerse y la fila crece si la letra no cabe; viajan en XLSX (estilo con nombre y `builtinId`, como Excel) y ODS (estilo «Excel Built-in», como LibreOffice) | pytest (59, incluye LibreOffice en cuatro sentidos) + unitarias + e2e escritorio y Pixel 7 con axe |
| Hipervínculos (Insertar → Hipervínculo, Ctrl+K y el menú de la celda), como Excel: página web, lugar de este libro (hoja y celda o nombre definido) o correo con asunto, texto que se muestra e información en pantalla; **solo direcciones seguras** (http, https, mailto, ftp, tel; archivos, programas y `javascript:` rechazados en el servidor); una tarjeta bajo la celda para abrir (otra pestaña, sin acceso a REQUIEM), modificar o quitar, y Ctrl+clic o Alt+Intro para seguirlo; el vínculo se mueve con la celda, deshacer exacto; viajan en XLSX, ODS, XML de Excel 2003 y HTML, y al importar los vínculos a archivos o programas quedan como texto con aviso | pytest (27, incluye LibreOffice en tres sentidos) + unitarias + e2e escritorio y Pixel 7 con axe |
| Agrupar y subtotales (Datos → Esquema), como Excel: grupos de filas y columnas hasta 7 niveles con el margen del esquema (línea por grupo, «−»/«+», botones de nivel), Alt+Shift+→/←, Mostrar y Ocultar detalle, Borrar esquema, Configuración del esquema y Ctrl+8; **Subtotales** con las 11 funciones de Excel (SUBTOTALES con rótulo en negrita y total general que no cuenta los subtotales de adentro), reemplazar o anidar, saltos de página, resumen arriba o abajo y «Quitar todos»; todas las filas de resumen se insertan en una sola operación (`rows_many`: 1,000 grupos en menos de un segundo), deshacer exacto; el esquema viaja en XLSX y ODS y se lee de XLS | pytest (19, incluye LibreOffice en tres sentidos) + unitarias + e2e escritorio y Pixel 7 con axe |
| Evaluar fórmula y Ventana de inspección (Fórmulas → Auditoría de fórmulas), como Excel: los pasos de la fórmula en el orden de Excel calculados en el servidor con el mismo evaluador (lo subrayado, el último valor en cursiva, solo la rama que toma SI/SI.ERROR/ELEGIR, rangos y argumentos de referencia sin reemplazar), «Paso a paso para entrar» en la fórmula de otra celda, un nombre, una tabla u otra hoja y «salir» con su valor, avisos de ALEATORIO, fórmula inválida y más de 500 pasos; la **ventana de inspección** (un panel que no tapa la hoja) con Hoja, Nombre, Celda, Valor y Fórmula de las celdas vigiladas de todo el libro, que se actualizan con cada cambio, «Ir a», agregar y eliminar con deshacer; las celdas siguen a las filas y columnas insertadas o eliminadas y viajan en XLSX (`cellWatches`) | pytest (10, incluye aislamiento entre organizaciones y Observador) + unitarias + e2e escritorio y Pixel 7 con axe |
| Objetos de dibujo (Insertar → Imagen, Formas, Íconos y Cuadro de texto; Inicio → Seleccionar objetos; Diseño de página → Organizar y el menú «Formato de forma»), como Excel: imágenes revisadas en el servidor (PNG, JPEG, GIF, WebP, BMP; sin metadatos, una sola vez por libro, con límites), 31 formas con texto, cuadros de texto y 72 íconos; dibujar arrastrando, mover, cambiar de tamaño y girar con el ratón, el dedo o el teclado, escribir en una forma, relleno, línea, texto, tamaño, giro, voltear, nombre y texto alternativo, traer y enviar, las 8 alineaciones, agrupar, duplicar y el panel de selección (ocultar, mostrar, renombrar, ordenar); todo con deshacer, se mueve con las filas y columnas y viaja en XLSX (formas, grupos, giro y volteo; lee los dibujos de Excel y avisa lo que no trae) y en ODS (las imágenes) | pytest (13, incluye aislamiento entre organizaciones, Observador y LibreOffice) + unitarias + e2e escritorio y Pixel 7 con axe |
| Gráficos (Insertar → Gráfico y el menú «Diseño de gráfico»), como Excel: columnas, barras, líneas y áreas (agrupadas, apiladas y 100 %), circular, anillo, dispersión, burbujas, radial, histograma, Pareto, cascada, embudo y combinados con eje secundario; los valores los calcula el servidor desde las celdas (filas ocultas, vacías, intervalos del histograma, Pareto, cascada y 6 líneas de tendencia con ecuación y R²) y el gráfico cambia al escribir; gráficos recomendados con vista previa, Seleccionar datos, cambiar tipo, cambiar entre filas y columnas, panel Formato (elementos, 10 paletas, series, ejes, opciones) y Guardar como imagen (PNG); los rangos siguen a filas, columnas, hojas y cortar y pegar, con deshacer. En XLSX van y vuelven como gráficos de Excel con sus rangos (histograma, Pareto, cascada y embudo como su equivalente clásico con una extensión que los restaura en REQUIEM) y se importan los de Excel, LibreOffice y Office 2016. Pendiente: ODS, Superficie, Mapa y Minigráficos (los gráficos dinámicos, en la fila de tablas dinámicas) | pytest (9 + 8 de archivos, incluye aislamiento entre organizaciones, Observador y LibreOffice) + unitarias + e2e escritorio y Pixel 7 con axe |
| Tablas dinámicas (Insertar → Tabla dinámica, la lista de campos y los menús «Analizar tabla dinámica» y «Diseño de tabla dinámica»; viajan en XLSX en los dos sentidos, comprobado con LibreOffice; gráficos dinámicos que siguen a su tabla dinámica, en la hoja y en XLSX; segmentaciones de datos de tablas dinámicas y de tablas en la hoja —insertar una por campo, clic, Ctrl + clic y selección múltiple, borrar filtro, los elementos sin datos atenuados, configuración con los 12 estilos y una lista con casillas para el teclado; lo elegido es el filtro del campo, con deshacer, y siguen a su destino—, también en XLSX como las guarda Excel 2010 y 2013 —comprobado con REQUIEM, openpyxl y LibreOffice; no probado en Excel, que no está disponible aquí—): origen en un rango, una columna completa o una tabla; áreas Filtros, Columnas, Filas y Valores con «Σ Valores»; 11 funciones de resumen y 9 formas de «Mostrar valores como» (porcentajes, acumulados, clasificación); agrupar fechas (años, trimestres, meses, días) y números en intervalos; ordenar por etiqueta o por valor, filtrar, contraer; diseños compacto, de esquema y tabular con subtotales y totales generales y 2 estilos; el resultado se escribe en las celdas como en Excel, se actualiza a pedido, sus celdas están protegidas, se mueve con las filas y su origen sigue a filas, hojas y tablas; en la hoja, botones para contraer, expandir y filtrar cada campo; crear en una hoja nueva se deshace en un paso; todo con deshacer | pytest (15 + 4 de XLSX con LibreOffice + 7 de gráficos dinámicos + 5 de segmentaciones + 4 de segmentaciones en XLSX (una con LibreOffice), incluye cálculos contra resultados hechos a mano) + Vitest (25) + e2e (tablas dinámicas, gráficos dinámicos y segmentaciones) con axe en escritorio y teléfono |
| Ir a especial y selección de varias áreas (Inicio → Buscar y seleccionar; Ctrl+clic, Ctrl+Enter), dividir ventana (Vista → Dividir ventana: dos o cuatro paneles con desplazamiento compartido y barras que se mueven) y vistas personalizadas (Vista → Vistas personalizadas: hoja activa, zoom, lo que se muestra, selección, inmovilizar y, si se pide, filas ocultas, filtro e impresión; con deshacer; todavía no en XLSX) | pytest (`test_spreadsheet_special.py`, `test_spreadsheet_views.py`) + unitarias + e2e escritorio y Pixel 7 con axe |
| Insertar → Símbolo (grupos, búsqueda por nombre o código, recientes), casillas de verificación en celdas (VERDADERO/FALSO, clic o Espacio), imagen en celda (con texto alternativo) y Formato → Colores alternos (estilos o colores propios, encabezado y pie, hechos con formato condicional: van a XLSX y ODS). Revisar → Comprobar accesibilidad (texto alternativo, encabezados de tabla, contraste, celdas combinadas, vínculos y nombres de hoja, con «Ir» a cada caso). Ecuación, dibujo, diagrama y fondo de hoja siguen «Próximamente» | pytest (`test_spreadsheet_checkbox.py`, `test_spreadsheet_accessibility.py`) + unitarias (`SymbolDialog.test.tsx`, `banding.test.ts`) + e2e escritorio y Pixel 7 con axe |
| Herramientas de datos (Fase 5): quitar duplicados, texto en columnas, recortar espacios, limpieza automática (nada cambia sin aceptarlo), estadísticas de columna, consolidar y relleno rápido (Ctrl+E, sin IA). «Transformar datos» y «Actualizar conexiones» siguen «Próximamente» | pytest (`test_spreadsheet_data_tools.py`) + unitarias + e2e escritorio y Pixel 7 con axe |
| IA en la hoja (Fase 6): preguntar, fórmula, analizar, limpiar, informe, explicar e historial; nada cambia sin que una persona con permiso lo acepte. Contesta con reglas; un modelo real necesita la clave del proveedor y **no se ha probado con uno real**. Ortografía en español e inglés sin servicios externos | pytest (`test_spreadsheet_ai.py`, `test_spreadsheet_spelling.py`) + unitarias + e2e escritorio y Pixel 7 con axe |
| 15 menús (se agregó «IA», documento maestro 21.2) más los menús contextuales «Diseño de tabla», «Formato de forma», «Diseño de gráfico», «Analizar tabla dinámica» y «Diseño de tabla dinámica», con 393 entradas: 310 disponibles (2 parciales) y 83 marcadas «Próximamente»; una prueba exige que cada opción disponible haga algo | unitarias + e2e con axe sin violaciones graves |


### Business Reality Engine
| Funcionalidad | Cómo se verificó |
|---|---|
| Modelo unificado: hechos con procedencia (datos / calculado / perfil), lo que falta, perfil del negocio, entidades, grafo de relaciones, instantáneas versionadas; aislamiento por organización | pytest + e2e |
| Simulación determinista mensual con 12 tipos de decisión y palancas genéricas; escenarios conservador/esperado/optimista desde rangos explícitos; sensibilidad; Monte Carlo solo con ≥ 6 meses de historia (semilla fija, reproducible); confianza, datos usados, cálculos; pide datos faltantes en vez de inventarlos; versiones que nunca se reescriben | pytest (incluye cálculos exactos verificados a mano) + e2e |
| Planes editables que se recalculan, aprobación humana, acciones por nivel (3 preparar · 4 interno · 6 alto impacto solo Líder) con idempotencia y auditoría | pytest + e2e |
| Resultados reales vs. simulación original, desviaciones, supuestos probables y calibraciones sugeridas | pytest + e2e |
| El asistente reconoce preguntas de decisión y lleva al simulador | pytest + e2e |

### Seguridad y crecimiento
| Funcionalidad | Cómo se verificó |
|---|---|
| Verificación en dos pasos (TOTP) con códigos de recuperación, anti-repetición e intentos limitados; sesiones abiertas; transferir el rango de Líder | pytest + e2e (código TOTP calculado en la prueba) |
| Prueba Premium de 14 días (una vez, sin tarjeta, vuelve sola a Gratis); avisos por correo al 80 % de un límite; reportes programados por correo; selector de hoja de Excel; panel interno de la plataforma | pytest |
| Ayuda: primeros pasos (también en la primera página) y preguntas frecuentes | e2e con axe |
| CI en GitHub Actions (lint, tipos, pruebas del servidor y de la interfaz, compilación) | archivo listo; se ejecuta en GitHub al subir cambios |
| Actualizar desde Google Sheets (bajo demanda y antes de cada automatización); si cambian los encabezados o se acabó el cupo de importaciones, avisa y no analiza datos viejos | pytest (Google simulado) + unitarias |
| Conteo anónimo de visitas (sin cookies, IP ni identificadores; respeta «No rastrear») y métricas de 30 días en el panel interno | pytest + unitarias + e2e (escritorio y móvil, con axe) |
| Facturas CFDI con Facturapi: datos fiscales del cliente, emisión por el operador con confirmación, sin duplicados (idempotencia y recuperación si se corta la red), descargas PDF/XML; **apagada sin `FACTURAPI_KEY`** | pytest con Facturapi simulado según su SDK oficial (incluye aislamiento en la base) + unitarias |
| Cada petición confirma su transacción antes de responder (antes, FastAPI confirmaba después de enviar la respuesta: una petición inmediata podía no ver lo recién guardado, por ejemplo una sesión recién creada) | pytest (todas las rutas) + e2e |
| Revisión de seguridad final: análisis estático, dependencias, secretos, RLS; corregidos: panel interno con correo verificado, topes por cuenta (contraseña) y por persona (2FA), IP real detrás de proxies, bloqueo por ráfagas, `cryptography` actualizada | pytest (incluye regresión del bloqueo) + prueba real con nginx + prueba de carga (`scripts/load_test.py`, resultados en SECURITY.md) |

### IA: enrutamiento y control de costos
| Funcionalidad | Cómo se verificó |
|---|---|
| Gratis: Gemini 2.5 Flash-Lite; Premium: Flash-Lite (simple) / Flash (compleja); Claude Sonnet listo como proveedor adicional; Opus nunca por omisión; modelos por plan en la BD | pytest (enrutamiento, techo del plan, Sonnet sin/con credencial). **Sin claves reales: no se probó contra Gemini/Claude en vivo.** |
| Registro de tokens y costo por organización y agente (RLS); presupuesto mensual por organización y global; caché; límite por minuto; pausa por cuota agotada sin cambiar a otro proveedor | pytest (14 pruebas nuevas, incluido aislamiento y que las claves no aparecen en respuestas) |
| Límites: Gratis 50/10/15/2/50/3 · Premium 1000/200/300/15/1000/15 (consultas/importaciones/exportaciones/automatizaciones/ejecuciones/miembros) | pytest + e2e |

### Rangos, planes y límites
| Funcionalidad | Cómo se verificó |
|---|---|
| Rangos: Líder, Colíder, Encargado (nuevo), Miembro, Observador; solo se gestionan rangos inferiores al propio (el Líder, todos); tabla «¿Qué puede hacer cada rango?» | pytest + unitarias. |
| IA por plan: Gratis = IA básica (modelo ligero, respuesta corta, menos contexto, sin memoria de la conversación); Premium = IA avanzada. Se indica en pantalla | pytest (modelos, tokens, contexto y memoria) + unitarias. |
| Límites mensuales por herramienta (asistente, importaciones, exportaciones) y de automatizaciones activas; 402 con mensaje claro | pytest + unitarias. |
| Tarjeta del plan con uso del mes y «Mejorar a Premium» en la primera página | unitarias + e2e con axe. |

### Cuentas y lanzamiento público
| Funcionalidad | Cómo se verificó |
|---|---|
| Recuperar contraseña por correo: enlace de un solo uso (1 h), solo el hash en la BD, misma respuesta exista o no la cuenta, cierra todas las sesiones | pytest + unitarias + **e2e de punta a punta** (escritorio y Pixel 7). |
| Cambiar contraseña (pide la actual, cierra las demás sesiones) y confirmar correo con reenvío | pytest + unitarias. |
| Invitaciones por correo (7 días) ligadas al correo invitado, cuentan para el límite del plan, se pueden cancelar/reenviar; registro desde la invitación sin crear otra organización | pytest + unitarias + **e2e**. |
| Envío de correo por SMTP; en desarrollo se imprime en consola; sin configurar → «no disponible» (nunca finge que envió) | pytest. **SMTP real no probado (sin proveedor contratado).** |
| Página pública de inicio con precios reales del servidor; aviso de privacidad y términos con datos `LEGAL_*` y marcadores visibles mientras falten | unitarias + e2e con axe (sin violaciones graves) en escritorio y móvil. **Plantillas legales sin revisión de abogado.** |

### Fase 8 — Facturación y producción
| Funcionalidad | Cómo se verificó |
|---|---|
| Stripe Checkout (MXN), portal, webhooks con firma v1 (rechaza firma falsa, ausente o antigua), idempotencia, upgrade/past_due/cancelación | pytest con Stripe simulado. **Sin claves reales: no se probó contra Stripe.** |
| Solo la persona propietaria administra pagos; Premium no puede volver a pagar; sin configuración → mensaje claro | pytest + unitarias. |
| Limitador de intentos compartido (claves en hash) | pytest. |
| La app no arranca en producción con configuración insegura | pytest. |
| Contenedores de producción completos | **Probado con Docker**: compilación, migraciones, página+API por el mismo dominio, CSP/HSTS, CSP sin bloqueos en Chromium real, cookie Secure, origen ajeno 403, roles sin superusuario, API sin root, worker activo. |
| Respaldo y restauración | **Probado**: mismo conteo de filas, versión de migración y RLS en 18 tablas tras restaurar. |

### Revisión general (auditoría)
- Barrido de las 69 rutas: sesión requerida, CSRF requerido, entradas basura nunca dan 500 (**encontró y corrigió** un 500 con caracteres nulos).
- Barrido de aislamiento entre empresas en las 22 rutas con identificador: sin fugas.
- axe-core en todas las pantallas (escritorio y Pixel 7): **corrigió** contraste bajo; sin errores de consola ni desbordes.
- Quitado el rectángulo azul al tocar; gramática singular/plural; encabezados de borradores saneados.

### Fase 7 — Agentes avanzados y automatizaciones
| Funcionalidad | Cómo se verificó |
|---|---|
| Inventario: hallazgos con filas de evidencia, valor, lento movimiento; lista de compra guardada SOLO al aprobar | pytest (cifras exactas) + e2e (nada en Reportes hasta aprobar). |
| Clientes: segmentos RFM con reglas explicables y fecha de referencia del archivo; lista de seguimiento aprobable | pytest. |
| Correo: clasificación; nunca a remitentes automáticos; borrador en Gmail solo tras aprobar, en el mismo hilo; jamás se envía | pytest con Gmail simulado (sin llamadas reales). |
| Automatizaciones: zona horaria, frecuencias, disparo único (SKIP LOCKED + idempotencia), errores registrados, RLS | pytest + e2e (crear, próxima ejecución, pausar). |
| Proceso de trabajo con cola en PostgreSQL; recuperación de ejecuciones interrumpidas | pytest (exclusión entre dos workers; el rol de la app sigue sin saltarse RLS). |
| Avisos técnicos solo para propietario/administrador (Configuración → Estado del sistema) | pytest (403 para miembros) + unitarias + e2e. |

### Fase 6 — Integraciones con Google
| Funcionalidad | Cómo se verificó |
|---|---|
| OAuth con PKCE S256 y `state` aleatorio de un solo uso (10 min, ligado a persona y organización; solo se guarda su hash) | pytest: reutilizar, caducado, de otra cuenta, inventado, cancelado → rechazados con código claro. |
| Permisos mínimos de solo lectura por servicio; se verifica lo concedido; autorización incremental | pytest (sin permisos de escritura en la URL; permisos no concedidos → error). |
| Tokens cifrados en reposo; nunca salen del servidor; jamás “conectado” sin intercambio real | pytest (bytes en BD no contienen el token; intercambio fallido → sigue “No conectado”). |
| Renovación automática del token; reconexión requerida con estado y último error visibles | pytest. |
| Sheets: buscar e importar por el flujo seguro (validación, vista previa, mapeo); Drive y Gmail de solo lectura (metadatos) | pytest + unitarias. |
| Desconectar: revoca en Google y borra tokens; auditoría de conexión, fallos, importación y desconexión | pytest. |
| Permiso `integrations.manage` (propietario/administrador); miembros solo leen; aislamiento entre organizaciones; plan | pytest + unitarias + e2e (sin credenciales: aviso honesto y botón deshabilitado). |
| **Sin credenciales de Google no se pudo probar contra Google real** | Todo se probó con un Google simulado (transporte HTTP). |

### Pendientes de la Fase 4 (completados)
| Funcionalidad | Cómo se verificó |
|---|---|
| Inteligencia financiera con fórmula visible por indicador, flujo acumulado, comparación elegible, categorías, observaciones, inusuales | pytest (cifras exactas, incluye un error real encontrado en e2e y corregido) + unitarias + e2e. |
| Asistente IA con partes etiquetadas (verificado/estimación/sugerencia), historial privado por persona (RLS), límite por hora, respaldo con reglas si falla el proveedor | pytest (incl. que al proveedor real solo van agregados) + unitarias + e2e. |
| Proveedor Gemini (clave en cabecera, nunca en la URL; errores controlados) | pytest con transporte simulado. **No se hizo ninguna llamada real.** |

### Imágenes flotantes (segunda ronda)
- 7 efectos nuevos estilo anime/manga/cómic, botón “Probar efecto”, carga rápida de fotos grandes (reducción única a 1024 px). Unitarias + e2e + revisión visual.

### Fase 5 — Reportes e inteligencia
| Funcionalidad | Cómo se verificó |
|---|---|
| Generar reporte desde un análisis completado (instantánea; idempotente; no cambia si luego se borra el conjunto) | pytest + unitaria + e2e. |
| Solo ejecuciones completadas (fallidas → 409 explicado) | pytest. |
| Comparación con el reporte anterior del mismo agente (cifras exactas de la diferencia) | pytest + unitaria. |
| Exportación CSV de reportes y conjuntos con BOM UTF-8 y **celdas `= + - @` tab/CR neutralizadas** | pytest (fórmulas `=HYPERLINK`, `@SUM`, título malicioso) + e2e (descarga real). |
| Imprimir / Guardar como PDF: la hoja de impresión oculta fondo, barras y botones | e2e con `emulateMedia('print')` en escritorio y móvil. |
| Eliminar reporte requiere `data.write` (lector → 403); exportaciones y creación auditadas | pytest. |
| Aislamiento: reportes y exportaciones de otra organización → 404; RLS sin contexto no ve filas | pytest. |
| Panel con datos reales (último análisis, recomendaciones sin duplicados, actividad, reportes); sin datos → incorporación | pytest + 2 unitarias + e2e. |

### Imágenes flotantes (petición del propietario)
| Funcionalidad | Cómo se verificó |
|---|---|
| Máximo 3 por usuario, elegidas de galería/archivos; recorte previo; reducción automática a 256 px | pytest (4.ª → 409) + unitarias + e2e. |
| Servidor re-codifica con Pillow, elimina EXIF/ubicación, rechaza no-imágenes y archivos > 2 MB; RLS por usuario | pytest (6). |
| Tamaño ajustable con límite; color y forma del efecto de choque configurables; rebote en pared pequeño; movimiento reducido respetado | unitarias de física/efectos + e2e. |

### Fase 4 — Agentes de IA
| Funcionalidad | Cómo se verificó |
|---|---|
| Catálogo y activación por organización; **plan gratuito: máximo 2 agentes activos** y 100 ejecuciones/mes, aplicados en el servidor | pytest (límites reducidos a 1 para probar el rechazo 402). |
| Ciclo de vida explícito con marcas de tiempo; **ejecuciones fallidas registradas** con código y sin trazas internas | pytest + e2e (dataset sin roles → falla explicada). |
| **Un agente no puede usar herramientas fuera de sus permisos** (incluso si su código lo intenta) | pytest (agente de solo lectura que intenta proponer cambios → falla `agent.tool_not_allowed`, sin aprobación creada). |
| **Solicitudes duplicadas no ejecutan dos veces**: clave de idempotencia en ejecuciones; decisión de aprobación atómica | pytest (segunda aprobación → 409, filas borradas una sola vez, un solo evento de auditoría). |
| Analista de datos: recomendaciones explicables a partir de la calidad; propone eliminar duplicados (requiere aprobación) | pytest + e2e (nada cambia hasta aprobar; luego 17 → 16 filas). |
| Analista financiero: total, movimientos, ticket promedio, mediana, serie mensual, cambio entre meses, concentración, movimientos inusuales con fila de origen, limitaciones (incl. mes incompleto y cambio influido por atípicos) | pytest con cifras exactas + e2e. |
| **Proveedor simulado claramente identificado** (insignia, aviso y uso “mock”, costo 0); **sin credenciales la app no falla** y usa el simulado | pytest + unitarias + e2e. |
| Adaptador de Claude (SDK `anthropic`, `claude-opus-5-5`, esfuerzo medio, respaldo del servidor ante rechazos, manejo de errores, costo estimado) | pytest con transporte HTTP simulado: forma exacta de la petición, cálculo de costo, rechazo y límite → errores controlados. **No se hizo ninguna llamada real.** |
| Si el proveedor falla, el análisis se entrega igual sin resumen | pytest. |
| Aislamiento: ejecuciones y aprobaciones de otra organización → 404; un agente no lee datasets ajenos; RLS | pytest. |
| Interfaz: agentes en vivo, ejecutar con clave de idempotencia, seguimiento del ciclo de vida, resultados, aprobar/rechazar, aprobaciones pendientes en la barra superior | 6 unitarias + 3 e2e × escritorio y móvil. |

### Diseño móvil (corregido a partir de capturas del propietario)
- Paneles de la barra superior: en el teléfono bajan desde arriba a todo lo ancho con rastro de gotas verde neón; nunca quedan cortados. E2E a 360 px.
- Barra superior a 360 px: todos los botones dentro de la píldora. E2E a 360 px.


### Fase 3 — Importación de CSV/XLSX
| Funcionalidad | Cómo se verificó |
|---|---|
| Validación por **contenido** (no por nombre ni MIME): CSV de texto, paquete XLSX real; extensión coherente | pytest: PDF, XLSX falso, binario, ZIP que no es libro, .xls/cifrado, archivo truncado → rechazados con código claro. E2E: XLSX disfrazado rechazado en la UI. |
| Sin macros ni fórmulas: `.xlsm` y libros con `vbaProject.bin` (aunque se renombren) rechazados; XLSX leído en modo solo-valores | pytest (libro con macro renombrado a .xlsx; fórmula sin valor guardado → celda vacía). |
| Anti zip-bomb, límites de tamaño, filas y columnas, y de almacenamiento del plan | pytest (bomba 20 MB → rechazada; límites de filas/columnas; plan sin espacio → 402). |
| Lectura: separador (`,` `;` tab `\|`) y codificación (UTF-8, BOM, Windows-1252) detectados; encabezados duplicados/vacíos normalizados; filas vacías omitidas | pytest. |
| Tipos con formatos de México: `$1,234.50`, `1.234,50`, `(1,000.00)`, `15%`, `dd/mm/aaaa`; montos con centavos = número | pytest (incluye un error real encontrado al revisar capturas y corregido). |
| Hallazgos explicables: faltantes, duplicados, tipos inconsistentes, atípicos, columnas vacías, filas con celdas de más — con filas de evidencia, por qué importa y qué hacer | pytest (filas exactas) + unitarias + e2e. |
| Mapeo de columnas (renombrar, tipo, rol, excluir) validado en servidor; conversión con conteo de fallos por columna; trazabilidad a la fila del archivo | pytest + e2e. |
| Historial, archivos pendientes, descartar, eliminar (libera almacenamiento), aviso de archivo duplicado | pytest + unitarias. |
| Permisos `data.read`/`data.write`, CSRF en la subida multipart, auditoría (incl. rechazos), **aislamiento por organización** en API y RLS | pytest. |
| Interfaz: arrastrar/elegir archivo, revisión, mapeo, reporte, filas paginadas; móvil sin desbordamiento | 6 unitarias nuevas + 2 e2e × escritorio y móvil. |


### Fase 2 — Autenticación, base de datos y multi-organización
| Funcionalidad | Cómo se verificó |
|---|---|
| Esquema PostgreSQL con migración Alembic (`users`, `organizations`, `organization_members`, `roles`, `permissions`, `role_permissions`, `plans`, `subscriptions`, `user_sessions`, `audit_logs`, `usage_records`) | Las pruebas ejecutan `downgrade base` + `upgrade head` en cada corrida. |
| **Row-Level Security** en todas las tablas de organización; la API usa un rol sin superusuario ni `BYPASSRLS` | pytest directo en SQL: sin contexto no se ve ninguna fila; con contexto de la org A no se ve ni se puede escribir nada de la B; el rol no puede saltarse RLS; auditoría solo de anexado. |
| Registro (crea usuario + organización + propietario + plan gratuito, de forma atómica) | pytest + unitaria + e2e por UI. |
| Contraseñas con **Argon2id**, longitud mínima 10, no igual al correo | pytest (hash `$argon2id$`, sin texto plano). |
| Inicio de sesión con mensaje genérico, rotación de token, límite de intentos (5/min) | pytest (respuesta idéntica para correo inexistente y contraseña errónea; 6.º intento → 429). |
| Sesiones en cookie `HttpOnly` + `SameSite=Lax`; token guardado solo como SHA-256; expiración; cierre de sesión invalida en servidor | pytest + e2e (inspección de cookie real). |
| CSRF: token ligado a la sesión obligatorio en todo POST/PATCH/DELETE; verificación de `Origin`; solo `application/json` | pytest + e2e. |
| Organizaciones: crear varias, cambiar la activa, renombrar, exportar (JSON), eliminar con confirmación | pytest + e2e (crear y cambiar por UI). |
| Miembros: listar, agregar (usuarios registrados), cambiar rol, quitar; protección del último propietario; nadie gestiona a alguien de rango superior | pytest + unitarias + e2e. |
| Roles del sistema `owner/admin/member/viewer` con 14 permisos; validación en servidor en cada endpoint | pytest (lector no puede gestionar ni ver auditoría). |
| Planes configurables en BD (gratis: 2 agentes, 3 miembros…; Premium: MXN $400/mes) y **límites aplicados en el servidor** | pytest (4.º miembro en plan gratuito → 402; regla “máx. 2 agentes” lista para la Fase 4). |
| Registro de auditoría (incl. intentos fallidos, que persisten aunque la petición falle) | pytest. |
| Errores de API con forma estable, sin trazas ni SQL; cabeceras de seguridad | pytest. |
| Frontend: inicio de sesión, registro, rutas protegidas, estado “API no disponible” con reintento, selector de organización (también en móvil), perfil con cierre de sesión, Configuración con cuenta/organización/miembros/plan/auditoría/datos, estado del sistema en vivo (`/api/health`) | 38 unitarias (API simulada) + e2e contra API real. |

### Dirección visual “espacio” (actualizada a petición del propietario)
| Funcionalidad | Cómo se verificó |
|---|---|
| Fondo: **la Tierra girando al centro** (WebGL2), una vuelta cada **120 s exactos**, todos los continentes pasan por la vista | Unitarias (periodicidad, las 36 franjas de longitud pasan por el centro). E2E en Chromium con reloj controlado: el fotograma a t y t+120 s es idéntico píxel a píxel; a t+30 s es distinto. |
| **Luces de ciudad solo de noche**: el lado iluminado no las muestra; el nocturno sí | Unitaria (`nightFactor`: 0 de día, 1 de noche, transición gradual). E2E: análisis de píxeles del lienzo (lado de día brillante; lado de noche oscuro con >40 puntos de luz cálida). Revisión visual de capturas. |
| Movimiento reducido (SO y preferencia en la app) → fotograma fijo | E2E: dos fotogramas a 30 s de distancia son idénticos. |
| Respaldo sin WebGL | Unitaria (jsdom sin WebGL → `data-status="fallback"`). |
| **Elegir el planeta del fondo**: la Tierra (solo gira), **Saturno** (anillos reales con la división de Cassini, sombras, vórtice polar; emite una luz púrpura tenue en toda la pantalla) o **Marte** (superficie con relieve; emite una luz rojo óxido tenue). En Configuración → «Fondo»; se recuerda en el navegador | Unitarias (preferencia y valor desconocido, respaldo sin WebGL de los tres, límites reales de los anillos en el shader, anillos abiertos ≈ 22° del lado iluminado y completos dentro del lienzo). E2E en escritorio y móvil: el selector cambia y recuerda la elección; Saturno y Marte giran y vuelven al mismo fotograma a los 120 s; píxeles del anillo B claros y de la división de Cassini oscuros; lado iluminado de Marte rojo anaranjado; la esquina de la pantalla se tiñe púrpura (Saturno) o rojo anaranjado (Marte) entre 3 y 30 niveles y nada con la Tierra; con movimiento reducido la luz no respira y el planeta no gira. Capturas revisadas. |
| **Tema negro o blanco con cambio «líquido»**: botón sol/luna en la barra superior (también en el teléfono) y Configuración → «Tema». Al cambiar, el color nuevo se esparce desde el botón con la orilla ondulada, salpicaduras por delante y gotas del color anterior que quedan atrás y se secan (1.2 s; View Transitions, o un lienzo de respaldo). Se recuerda en el navegador y se aplica antes de dibujar. Tema blanco con contraste AA, planeta como acuarela, luz de Saturno y Marte por multiplicación y hoja de cálculo blanca con los colores exactos de Excel en las tablas. Con movimiento reducido, cambio inmediato | Unitarias (forma: determinista por semilla, mismos comandos en todos los cuadros para interpolar, nace en el botón y termina cubriendo la pantalla, salpicaduras por delante, gotas siempre dentro de la mancha y con el giro contrario, ninguna al final; cambio: View Transitions con el recorte animado, respaldo de lienzo, movimiento reducido, tocar de nuevo mientras corre; preferencia: valor desconocido, `data-theme`, etiquetas del navegador, se recuerda). E2E en escritorio y móvil: la figura nace en el centro del botón, el fondo y la barra del navegador cambian, se recuerda antes de arrancar la app, Configuración con movimiento reducido cambia sin animación, hoja blanca con el estilo de tabla exacto; auditoría de accesibilidad (axe) de todas las pantallas también en blanco. Capturas revisadas a media animación en los dos sentidos. |
| Rediseño estilo misión espacial / editorial: negro espacial, vidrio translúcido, acción principal blanca, acento menta, tono cálido solar; barra lateral y superior flotantes; portada “CONTROLA. ANALIZA. DECIDE.” con estado del sistema en vivo e indicadores **reales** (organizaciones, miembros/límite, agentes activos/límite); acceso con titular editorial | Unitarias + e2e de navegación y sin desbordamiento horizontal en 7 rutas × escritorio y móvil; capturas revisadas. |

### Fase 1 — Fundamento visual (sigue vigente)
Shell responsivo, búsqueda de módulos, idiomas es/en, panel con onboarding y demo etiquetada, estados de carga/vacío/error. El ciclo de color de 120 s original se sustituyó por la rotación terrestre de 120 s.

## 🟡 Implementado pero no probado automáticamente
- Navegadores distintos de Chromium (Safari/iOS, Firefox).
- Respaldo de vidrio sin `backdrop-filter`.
- Rendimiento del globo en GPUs móviles reales.
- Envío real por SMTP, Stripe con claves reales, Google con credenciales del propietario y proveedores de IA reales (todos probados con simuladores).
- Despliegue real con HTTPS y dominio propio.

## 🟠 Simulado (etiquetado en la interfaz)
- **Resúmenes de IA** cuando `AI_PROVIDER=mock`: etiquetados “Simulado · sin IA real” (los cálculos sí son reales).
- **Demostración sin servidor** (`npm run build:demo`): API simulada en el navegador con aviso permanente; no envía correos (lo dice) ni importa archivos.

## ⏳ Pendiente (requiere decisiones o contrataciones del propietario)
- Contratar hosting + dominio, proveedor SMTP con dominio verificado y activar Stripe (primero en modo de prueba).
- Completar `LEGAL_*` y revisar con un abogado el aviso de privacidad y los términos.
- Verificación de la app por Google para ofrecer Gmail a usuarios externos.
- Sincronización con Google Sheets: hecha y probada con Google simulado; falta probarla con tus credenciales reales.
- Facturas CFDI: abrir cuenta en Facturapi, subir tu CSD, ensayar con la llave de prueba y confirmar con tu contador la clave de producto y el IVA (ver DEPLOYMENT.md §4.a).

## Resultados de la candidata a lanzamiento (2026-12-21, ejecutados en este contenedor)
```
backend:  ruff + ruff format + mypy (167 archivos) → sin problemas
          pytest                → 1,187 aprobadas (PostgreSQL 16 real; correo, Google, Stripe, Facturapi e IA simulados)
frontend: tsc + eslint (0 avisos) → sin problemas
          vitest                → 66 archivos, 428 aprobadas
          npm run build         → correcto
          playwright (e2e)      → 189 aprobadas, 1 omitida a propósito, 0 fallidas (escritorio y Pixel 7, con axe)
docker:   docker-compose.prod.yml con Caddy HTTPS y ENVIRONMENT=production probado en local; respaldo y
          restauración ensayados (detalle en release/D-REPORTE-DE-DESPLIEGUE.md)
```
Las dos corridas completas de punta a punta anteriores encontraron un error real de la hoja (un aviso se perdía si
llegaba justo al vencer el anterior; corregido con prueba) y dos problemas de las pruebas (código de dos pasos en el
borde de 30 s y comprobaciones de 5 s con la CPU del contenedor saturada); detalle en release/A §3–4.

## Resultados de la última ejecución (2026-11-30)
```
backend:  ruff + mypy (strict)  → sin problemas · bandit: 0 medios/altos · pip-audit: 0 vulnerabilidades
          pytest                → 259 aprobadas (PostgreSQL 16 real; correo, Google, Stripe, Facturapi e IA simulados)
frontend: lint + typecheck      → 0 problemas · npm audit: 0 vulnerabilidades
          npm run test          → 145 aprobadas
          npm run e2e           → 121 aprobadas, 1 omitida a propósito (escritorio y Pixel 7, incluye auditoría axe y la hoja de cálculo)
carga:    2 procesos, 50 personas sin pausa → 133 peticiones/s, 0 errores (detalle en SECURITY.md)
docker:   docker-compose.prod.yml probado de punta a punta; respaldo y restauración probados; nginx validado
```

Ejecución más reciente (2026-12-18, con Evaluar fórmula y Ventana de inspección): backend `ruff` + `mypy` sin problemas
y **pytest 1,105 aprobadas**; frontend lint + typecheck sin problemas y **Vitest 352 aprobadas**; e2e de la hoja de
cálculo: 41 de 42 aprobadas en la corrida completa (escritorio y Pixel 7) y la que falló una vez («defined names» en
escritorio, al deshacer la eliminación de un nombre) pasó al repetirla en ambos. **Causa encontrada y corregida (commit 45ae2dc):** al cerrarse un cuadro, el foco vuelve a
la hoja en el siguiente cuadro de animación; una tecla pulsada en ese instante caía en la página y se perdía (Ctrl+Z no
hacía nada) y un campo enfocado en ese instante (el cuadro de nombres) perdía el foco. Ahora los atajos con Ctrl que
caen en la página llegan a la hoja y el foco diferido no quita el foco a un campo de texto; dos pruebas de Vitest
fallan sin la corrección y la prueba e2e pasó 10 de 10. La prueba nueva de Evaluar fórmula e inspección pasa en
escritorio y Pixel 7.
