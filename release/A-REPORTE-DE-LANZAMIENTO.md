# A. Reporte de lanzamiento

Fecha: 2026-12-21 · Rama: `claude/requiem-control-spec-f0630a` · Candidata a versión pública.

## 1. Resumen

REQUIEM CONTROL es una sola plataforma para PyMEs: importa los datos del negocio, los valida, calcula indicadores con
la fórmula visible, simula decisiones y propone acciones que una persona aprueba. Incluye REQUIEM Spreadsheet, un
editor de hojas de cálculo compatible con XLSX con el cálculo en el servidor.

**Estado:** el código es una candidata a lanzamiento. Se probó completo, incluido el despliegue de producción en
local. **No está publicado**: falta contratar el servidor y el dominio y conectar el correo saliente (ver la lista F).
Nada se presenta como si funcionara sin funcionar: lo que depende de un servicio externo no conectado lo dice en
pantalla.

## 2. Qué se hizo en la misión

| Día | Trabajo | Resultado |
|---|---|---|
| 1 · Auditoría y estabilización | Todas las baterías de pruebas, herramientas de seguridad, inventario de funciones y clasificación A–D (documento B) | Se encontró y corrigió un 500 poco frecuente al registrarse (choque del identificador aleatorio de la organización) |
| 2 · Recorrido principal | Página pública → registro → panel → importar → analizar → reportes → hojas → configuración, con datos ficticios, en escritorio y Pixel 7 | Textos corregidos donde no coincidían con lo que pasaba (§4) |
| 3 · Seguridad, fiabilidad y experiencia | XML de archivos subidos con `defusedxml`; capacidades públicas solo sí/no; correo honesto; nota de IA solo para administradores; dependencias sin avisos; las secciones se cargan al abrirlas y una que falla ya no deja la pantalla en blanco | Documento C |
| 4 · Candidata a lanzamiento | Congelamiento, baterías completas, compilación de producción, despliegue de producción completo en local con HTTPS, recorrido de cuenta nueva, documentos A–F | Documento D; se encontró y corrigió un script bloqueado por la CSP de producción, y en las corridas finales dos errores de la hoja (§4) |

Commits de la misión (en orden): `18407fe`, `20ef723`, `61e6d50`, `1057ffe`, `e2de1bb`, `87b8103`, `300ab2f`, y el de
las últimas correcciones con estos documentos.

## 3. Pruebas ejecutadas (resultados reales)

Resultados de las corridas finales sobre el código congelado, todas ejecutadas el 2026-12-21 en este contenedor.

### 3.1 Baterías completas

| Batería | Resultado |
|---|---|
| Servidor: `ruff`, `mypy` estricto | Sin problemas (`mypy` en 167 archivos; `ruff check` y `ruff format --check`) |
| Servidor: pytest (PostgreSQL 16 real; correo, Google, Stripe, Facturapi e IA simulados) | **1,187 aprobadas**, 0 fallidas (3 min 51 s) |
| Interfaz: `tsc`, `eslint --max-warnings 0` | Sin problemas |
| Interfaz: Vitest | 66 archivos, 428 pruebas aprobadas |
| Interfaz: compilación de producción | Correcta |
| De punta a punta: Playwright contra la API real y PostgreSQL, escritorio y Pixel 7, con auditoría de accesibilidad axe en cada pantalla, tema oscuro y claro | **Corrida final: 189 aprobadas, 1 omitida a propósito, 0 fallidas** (39 min). Antes hubo dos corridas completas: la primera dio 1 fallida (un aviso de la hoja se perdía: error real, corregido) y la segunda 3 fallidas (la prueba de dos pasos en el borde de un intervalo de 30 s y comprobaciones de 5 s con la CPU del contenedor saturada: corregidas las pruebas). Repeticiones de comprobación: la de la ventana de inspección 18 de 18; las tres afectadas 40 de 40 |
| Despliegue de producción en local (Docker, Caddy HTTPS, `ENVIRONMENT=production`) | Correcto; detalle en D §3 |
| Recorrido de cuenta nueva sobre el despliegue de producción (escritorio y Pixel 7) | Sin errores de consola, sin 500, sin desborde horizontal; fórmula guardada y recalculada tras recargar |
| bandit · pip-audit · npm audit | 9 avisos `B608` revisados (ninguno explotable) · 0 · 0 |

### 3.2 Lo que cubren (lo que pidió la misión)

| Área | Cobertura |
|---|---|
| Registro e inicio de sesión | pytest (`test_auth.py`, `test_accounts.py`) + e2e + despliegue de producción |
| Persistencia de la sesión | e2e (recargar) + despliegue de producción (cookie `Secure`/`HttpOnly`) |
| Aislamiento entre organizaciones | pytest (`test_isolation_sweep.py`, RLS en SQL directo) |
| Permisos | pytest (`test_permissions.py`, `test_route_sweep.py`) + e2e |
| Navegación | e2e de todas las pantallas en escritorio y teléfono |
| Importar y validar | pytest de ingestión y de archivos (incluye bombas zip y XML con entidades) + e2e |
| Analítica | pytest con cifras exactas (finanzas, realidad del negocio, simulaciones) + e2e |
| Restricciones del plan | pytest (402 en el servidor) + e2e |
| Errores | barrido de rutas (nunca 500 con entradas basura) + Vitest (`pageBoundary.test.tsx`) |
| Diseño en teléfono | e2e en Pixel 7 + revisión de capturas a 360 px |
| Compilación de producción | `npm run build` + imágenes Docker |

Todas las pruebas usan datos ficticios.

## 4. Correcciones encontradas en esta misión

| Problema | Corrección |
|---|---|
| 500 al registrarse si el identificador aleatorio de la organización chocaba | Reintento con punto de guardado; prueba de regresión |
| «Te enviamos un enlace» aunque el servidor no envía correos | 503 `email.not_configured`; la pantalla lo dice |
| La página pública prometía Gmail, IA real, contacto y pago de Premium sin saber si estaban conectados | Capacidades públicas solo sí/no; la página muestra «Próximamente» donde corresponde |
| Cualquier miembro veía qué variable del servidor faltaba para la IA | Solo quien administra |
| XML de archivos subidos sin protección contra entidades | `defusedxml` |
| Una sección que fallaba dejaba la pantalla en blanco | `PageBoundary` con reintentar y aviso de versión nueva |
| Primera carga de 1.43 MB en un solo archivo | Secciones bajo demanda (detalle en §5) |
| El panel decía «todavía no hay datos» justo después de importar | Ahora dice que ya hay datos y cómo analizarlos |
| «Gastos −$0» con un archivo sin gastos | `$0`; el servidor ya no devuelve `-0.0` |
| Etiquetas del panel encimadas en el teléfono | Dos columnas en pantallas angostas |
| Hojas de cálculo decía «Gráficos: próximamente» aunque ya funcionan | Texto con lo que hay hoy |
| El script del tema estaba en línea y la CSP de producción lo bloqueaba | Archivo propio; prueba que lo vigila |
| «Confirma tu correo» sin correo configurado (aviso y lista de primeros pasos) | Solo aparece si el servidor envía correos |
| Hojas: un aviso («Se agregó 1 inspección») podía desaparecer al instante si llegaba justo cuando vencían los 6 s del aviso anterior (lo encontró la corrida final de punta a punta: 2 de cada 12 repeticiones) | Cada aviso tiene su número y el temporizador viejo solo cierra el suyo; prueba unitaria; la prueba de punta a punta pasó 18 de 18 |
| Hojas: si el libro cambiaba en otra ventana, un cuadro que esperaba guardar se quedaba «ocupado» para siempre | Los cambios en cola reciben el aviso de conflicto; prueba unitaria que falla sin la corrección |
| Pruebas de punta a punta: la de verificación en dos pasos usaba el código del intervalo de 30 s anterior y fallaba si justo empezaba otro (el servidor lo rechazaba con razón) | La prueba espera al inicio de un intervalo y sigue comprobando la tolerancia de un intervalo |
| Pruebas de punta a punta: tras recargar, Configuración tardó hasta 4.8 s en el contenedor de pruebas (dos procesos y varias pestañas dibujando el planeta con WebGL por software) y algunas comprobaciones de 5 s fallaban; cada petición respondía en milisegundos | Las comprobaciones esperan hasta 10 s (revisan el estado, no la velocidad); las tres pruebas afectadas pasaron 40 de 40 |

## 5. Rendimiento

| Medida | Antes | Después |
|---|---|---|
| JavaScript de la primera carga | un archivo de 1.43 MB (~427 KB comprimido) | ~255 KB comprimidos en dos archivos; cada sección (por ejemplo Hojas de cálculo, ~134 KB comprimidos) se descarga al abrirla |
| Primera carga de la página pública (local, Chromium) | — | 0.5–1.1 s en el despliegue de producción |
| Memoria del servidor en reposo | — | ~570 MB en total (cabe en un VPS de 2 GB) |

No se agregó infraestructura de pago ni se cambió de proveedor.

## 6. Estado de cada capacidad

| Capacidad | Estado |
|---|---|
| Cuentas, organizaciones, rangos, permisos, aislamiento | **Real** |
| Importar CSV/XLSX, validar, analizar, reportes, exportar | **Real** |
| Inteligencia financiera (cada cifra con su fórmula y su fuente) | **Real**; no sustituye a un contador (lo dice) |
| Realidad del negocio, simulaciones, planes de decisión | **Real**; los supuestos se muestran separados de los hechos |
| Hojas de cálculo (191 funciones, tablas, filtros, gráficos, tablas dinámicas, XLSX/ODS/CSV) | **Real**; 115 opciones de fases posteriores aparecen como «Próximamente» |
| Inventario, clientes, automatizaciones | **Real** |
| Agentes de IA | **Limitado**: los cálculos son reales; el resumen en texto es simulado y etiquetado hasta conectar Gemini o Claude |
| Recuperar contraseña, confirmar correo, invitar | **No disponible** hasta configurar SMTP (lo dice) |
| Google Sheets, Drive, Gmail | **No disponible** hasta configurar OAuth («No conectado» / «Próximamente») |
| Contratar Premium | **No disponible** hasta configurar transferencia o Stripe («próximamente»); la prueba de 14 días sí funciona |
| Facturas CFDI | **No disponible** hasta configurar Facturapi |
| Datos de demostración | **Vista de demostración**, siempre etiquetada como ficticia |
| Eliminar la cuenta personal | **Limitado**: por solicitud escrita (la organización sí se elimina desde la app) |
| Spreadsheet fases 4m a 11 | **Futuro** (documento E) |

## 7. Decisiones

- No se eliminó ninguna función ni código. Lo incompleto quedó como «Próximamente», desactivado o dependiente de un
  servicio que el operador conecta (documento B).
- La fase 4m de Spreadsheet y la fase 5 se pospusieron para dedicar la misión al lanzamiento; quedan en el plan.
- No se contrató, activó ni consumió ningún servicio de pago.

## 8. Requiere acción humana

Lista completa en el documento F. En resumen:

1. **Autorizar y contratar** VPS y dominio, y publicar.
2. **Correo SMTP** con dominio verificado.
3. **Datos legales** y **revisión de un abogado** del aviso de privacidad y los términos.
4. **Confirmar el precio** de Premium (MXN $400/mes) y los límites de cada plan; impuestos con un contador.
5. **Probar en vivo** cada servicio externo al conectarlo (ninguno se probó contra el servicio real).

## 9. Documentos

| Documento | Contenido |
|---|---|
| [B. Inventario de funciones](B-INVENTARIO-DE-FUNCIONES.md) | Cada función con su clase A–D, su estado final y sus pruebas |
| [C. Reporte de seguridad](C-REPORTE-DE-SEGURIDAD.md) | Herramientas, cambios, verificación en producción y riesgos |
| [D. Reporte de despliegue](D-REPORTE-DE-DESPLIEGUE.md) | Estado, arquitectura, verificación, variables (solo nombres), pasos |
| [E. Hoja de ruta](E-HOJA-DE-RUTA.md) | Lo que sigue, de lo inmediato a lo de mediano plazo |
| [F. Lista de lanzamiento](F-LISTA-DE-LANZAMIENTO.md) | Verificado · con limitaciones · revisión humana · antes de abrir al público |
