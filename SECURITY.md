# SECURITY — REQUIEM CONTROL

## 1. Controles implementados (Fases 1–6) — todos con pruebas automatizadas

| Área | Control |
|---|---|
| Contraseñas | Argon2id (argon2-cffi, parámetros OWASP), re-hash automático si cambian los parámetros, mínimo 10 caracteres, no igual al correo. Nunca se registran ni se devuelven. |
| Enumeración de cuentas | Inicio de sesión con respuesta idéntica para correo inexistente y contraseña errónea; se verifica contra un hash ficticio para igualar tiempos. (El registro sí informa “correo ya usado”: compromiso habitual, documentado.) |
| Fuerza bruta | 5 intentos por minuto por IP+correo en login y por IP en registro → 429; además un tope por cuenta sin importar la IP (20 intentos cada 15 min; se reinicia al entrar bien). Compartido entre procesos (PostgreSQL), con su propio grupo de conexiones. |
| Sesiones | Token aleatorio de 256 bits en cookie `HttpOnly`, `SameSite=Lax`, `Secure` en producción (`COOKIE_SECURE=true`); en BD solo `sha256(token)`; token nuevo en cada inicio de sesión (anti-fijación); expiración (7 días por defecto); cierre de sesión borra la sesión en el servidor; limpieza de sesiones caducadas. |
| CSRF | Token por sesión exigido en todo POST/PATCH/DELETE autenticado (comparación en tiempo constante), guardado solo en memoria del frontend; además: verificación de `Origin`, solo `application/json`, cookies `SameSite=Lax`. |
| Autorización | Roles `owner > admin > member > viewer` y 14 permisos en BD; `require_permission` en cada endpoint; nadie puede gestionar a un miembro de rango superior; la organización conserva al menos un propietario; el rol de propietario no se asigna al agregar. |
| Aislamiento multi-tenant | (1) La organización activa sale de la sesión y de una membresía verificada, nunca de un parámetro del cliente; las rutas usan `/current`. (2) **PostgreSQL RLS** en todas las tablas con `organization_id`, contexto por transacción, y la API conecta con `requiem_app` (sin superusuario ni `BYPASSRLS`); las migraciones usan otro rol (`requiem_owner`). (3) Pedir una organización ajena o inexistente da la misma respuesta. |
| Límites del plan | Leídos de la tabla `plans` y aplicados en el servidor (p. ej. máximo de miembros → 402; regla de 2 agentes activos lista para la Fase 4). Nunca se confía en una bandera del frontend. |
| Validación | Pydantic con `extra="forbid"` (campos desconocidos → 422), longitudes máximas, correo validado; SQL siempre parametrizado (SQLAlchemy); tamaño máximo de cuerpo JSON. |
| Errores | Forma estable `{"error": {code, message}}`; errores 500 genéricos con detalle solo en el log del servidor; sin trazas ni SQL al cliente. |
| Cabeceras | `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`, `Cache-Control: no-store` en `/api`. Documentación OpenAPI desactivada en producción. |
| Auditoría | `audit_logs` de solo anexado (la API no tiene UPDATE/DELETE): registro, login, fallos de login (persisten aunque la petición falle), cambio de organización, cambios de miembros, edición, exportación y eliminación. Sin contraseñas ni tokens. |
| Archivos subidos | Formato por contenido (firma y estructura), nunca por nombre/MIME; sin macros (`.xlsm`, `vbaProject.bin`), sin libros cifrados ni `.xls`; anti zip-bomb (tamaño descomprimido y razón de compresión); XLSX en modo solo-valores (no se evalúan fórmulas ni vínculos externos); CSV debe ser texto; límites de 10 MB / 100,000 filas / 200 columnas y de almacenamiento del plan; el archivo se guarda en la base de datos bajo RLS; los rechazos se auditan. |
| Agentes de IA | Herramientas permitidas por agente en la base de datos y verificadas en cada llamada; sin ejecución de código arbitrario; acciones que modifican datos solo como **propuestas** que ejecuta el servidor tras aprobación humana atómica (idempotente); límites de plan en el servidor; ejecuciones y aprobaciones con RLS y auditoría. Al proveedor de IA solo se envían **hechos agregados** (no filas), marcados como datos y no instrucciones (mitiga *prompt injection* desde columnas o celdas). Las credenciales del proveedor solo existen en el servidor; sin credencial se usa el proveedor simulado. |
| Exportaciones (Fase 5) | CSV con neutralización de inyección de fórmulas (celdas de texto que empiezan con `=`, `+`, `-`, `@`, tab o CR reciben `'`; los números no se alteran); nombre de archivo saneado; descarga solo con sesión y permiso `data.read`; auditadas (`report.export`, `data.export`). Reportes con RLS; borrar requiere `data.write`. |
| Imágenes de usuario | Solo PNG/JPEG/WebP/GIF verificados por Pillow (no por nombre), máx. 2 MB y límite de píxeles; re-codificadas a WebP ≤256 px (se descartan EXIF/GPS y cualquier carga oculta); máx. 3 por usuario; RLS por usuario; servidas con `Content-Type` fijo y `nosniff`. |
| Integraciones (Fase 6) | OAuth oficial con PKCE (S256) y `state` de un solo uso (hash en BD, 10 min, ligado a persona+organización, protegido además por RLS); permisos mínimos de solo lectura y verificación de los concedidos; tokens y verificador PKCE cifrados (Fernet) con clave solo en el servidor; los tokens nunca se envían al navegador; la clave va en cabecera (no en URL); revocación al desconectar; errores persistidos sin datos sensibles; permiso `integrations.manage`; límite del plan en el servidor. |
| Asistente IA | Solo contexto agregado (nunca filas) marcado como datos; conversaciones privadas por persona (RLS por organización **y** usuario); 30 preguntas/hora; si el proveedor falla se responde con reglas y se indica. |
| Agentes de la Fase 7 | Toda acción con efecto es una propuesta con aprobación humana atómica: listas → reporte; correo → solo BORRADOR en Gmail (permiso `gmail.compose` opcional y aparte), nunca envío; destinatarios validados; no se responde a remitentes automáticos; del correo solo se usan metadatos y un fragmento. |
| Worker y automatizaciones | Funciones `SECURITY DEFINER` que solo devuelven identificadores (cola y automatizaciones vencidas, `SKIP LOCKED`); cada trabajo se ejecuta con el contexto RLS de su organización; idempotencia por automatización y fecha. |
| Datos personales | Exportación JSON de la organización (`org.export`) y eliminación completa con confirmación por identificador (`org.delete`, borrado en cascada). |
| Secretos | Ninguno en el repositorio. `.env` ignorado por Git. Contraseñas de `init_dev_db.sh` son solo para desarrollo local y se pueden sobrescribir por variables. |
| Frontend | React escapa todo; sin `dangerouslySetInnerHTML` ni `eval`; sin CDNs de terceros; `localStorage` solo para preferencias de interfaz; redirección tras login solo a rutas internas (sin redirección abierta). |

| Cobros (Fase 8) | Sin datos de tarjeta (Stripe Checkout). Webhook: firma HMAC-SHA256 v1 verificada antes de leer, tolerancia 5 min (anti-repetición), idempotencia por evento, plan cambiado solo vía funciones SECURITY DEFINER acotadas; solo `billing.manage` (propietario) inicia pagos. |
| Producción | La app no arranca con configuración insegura; contenedor sin root; nginx con CSP estricta, HSTS, nosniff, DENY, Permissions-Policy; docs de API ocultas; respaldos cifrables y con permisos 600. |
| Recuperación y verificación | Tokens aleatorios de 256 bits enviados por correo; en la BD solo su SHA-256; un solo uso (bloqueo de fila), caducidad 1 h (contraseña) / 48 h (correo); pedir uno nuevo invalida el anterior. «Olvidé mi contraseña» responde igual exista o no la cuenta y tiene límite por IP y por correo. Restablecer cierra todas las sesiones; cambiar la contraseña exige la actual y cierra las demás. Aviso por correo de cada cambio. |
| Invitaciones | Token hasheado, 7 días, ligado al correo invitado (otra cuenta no puede usarlo), aceptación en una función SECURITY DEFINER acotada, cuentan para el límite de miembros del plan; tabla con RLS. Los encabezados de correo se limpian de saltos de línea. |
| Costos de IA | Claves de proveedores solo en el servidor (nunca en el navegador ni en respuestas; verificado en el paquete compilado). Enrutador con techo por plan, presupuestos por organización y global, caché por organización, límite por minuto y pausa ante cuota agotada; registro `ai_usage_events` con RLS. |
| Verificación en dos pasos | TOTP (RFC 6238) sin dependencias; secreto cifrado con Fernet; se activa solo tras confirmar un código; segundo paso con token de un solo uso (hash, 5 min, 5 intentos) y además un tope por persona (10 códigos cada 15 min sumando todos sus desafíos); un código no se acepta dos veces; 8 códigos de recuperación de un solo uso guardados como hash; desactivar exige contraseña + código. |
| Acciones del motor | Niveles 1–6 con permiso por nivel (Líder para alto impacto), transición atómica, idempotencia y auditoría; nada se ejecuta solo por estar en un plan. |
| Caracteres nulos | Rechazados en URL; errores de datos de PostgreSQL → 422 (nunca 500). |

| Panel de la plataforma | Solo para correos en `PLATFORM_ADMIN_EMAILS` **verificados** (si no, cualquiera que registrara ese correo antes que el operador entraría). Sin correo configurado, el operador verifica el suyo desde el servidor: `python -m app.admin_cli verify-email` (pide confirmación y queda en la auditoría). |
| IP real | nginx (`set_real_ip_from` redes internas + `real_ip_recursive`) entrega a la API solo la IP real del visitante; lo que el visitante escriba en `X-Forwarded-For` no sirve para hacerse pasar por otra IP y saltarse los límites. |
| Facturas CFDI (Facturapi) | Apagada sin `FACTURAPI_KEY` (sin llamadas al proveedor); la llave solo en el servidor; emisión solo por quien opera la plataforma, con confirmación, por pago confirmado; idempotente (bloqueo de fila + clave de idempotencia + búsqueda por identificador externo para no duplicar si se cortó la red); datos fiscales y facturas con RLS (solo el Líder los cambia); descargas PDF/XML solo de facturas propias. |
| Métricas de visitas | Anónimas: sin cookies, sin IP, sin identificadores; del origen solo el dominio validado; respeta «No rastrear» y GPC; límite por IP. |

### Revisión final antes del lanzamiento (29 de noviembre de 2026)

| Revisión | Resultado |
|---|---|
| Análisis estático del servidor (bandit) | 0 hallazgos de severidad media o alta; 3 bajos, falsos positivos (una URL pública y números aleatorios para simulaciones y datos de ejemplo). |
| Dependencias del servidor (pip-audit) | `cryptography 46.0.7` tenía 7 avisos conocidos → actualizada a 50.0.2. Ahora: 0 vulnerabilidades conocidas. |
| Dependencias de la interfaz (npm audit) | 0 vulnerabilidades. |
| Secretos en el historial de Git | Ninguno (claves de Google, Stripe, GitHub, AWS, Anthropic, llaves privadas); ningún `.env` versionado. |
| Aislamiento en la base de datos | RLS activo en todas las tablas con `organization_id` a las que la app tiene acceso; `billing_events` solo vía funciones acotadas; ninguna función `SECURITY DEFINER` sin `search_path` ni ejecutable por PUBLIC; el rol de la app no es superusuario ni salta RLS. (RLS no está «forzado» a propósito: las funciones acotadas corren como dueño y la app nunca es dueña de las tablas.) |
| **Corregido:** panel con correo sin verificar | Ver «Panel de la plataforma». |
| **Corregido:** IP falsificable detrás de proxies que agregan `X-Forwarded-For` (Cloudflare, Render, Fly) | Probado con la imagen real de nginx: antes la API tomaba la IP inventada; ahora la real. |
| **Corregido:** adivinar contraseñas desde muchas IPs / códigos 2FA pidiendo desafíos nuevos | Topes por cuenta y por persona (ver arriba). |
| **Corregido:** bloqueo con ráfagas (encontrado en la prueba de carga) | El limitador usaba el mismo grupo de conexiones que la petición; con más de 15 peticiones simultáneas por proceso se bloqueaban entre sí 30 s y fallaban con 500. Ahora tiene su propio grupo; prueba de regresión incluida. |
| Prueba de carga (`scripts/load_test.py`, 2 procesos como en producción, 4 núcleos compartidos con el generador) | 25 personas sin pausa: 147 peticiones/s, 0 errores, mediana 11–39 ms. 50 personas sin pausa: 133 peticiones/s, 0 errores, mediana 126–299 ms, p95 ≈ 1 s. 40 inicios de sesión simultáneos: 0 errores, mediana 1.7 s (Argon2 es lento a propósito). Una persona real hace una petición cada varios segundos, así que esto equivale a cientos de personas activas a la vez. Es indicativo: en un servidor de 1–2 núcleos los números serán menores. |

### Revisión de la misión de lanzamiento (21 de diciembre de 2026)

Detalle completo en [`release/C-REPORTE-DE-SEGURIDAD.md`](release/C-REPORTE-DE-SEGURIDAD.md).

| Revisión | Resultado |
|---|---|
| bandit `-ll` | 9 avisos medios de confianza baja, todos `B608` (SQL armado con texto), revisados: nombres de eje constantes en `sheets/ops.py` con valores como parámetros, y el `.sql` **descargable** de `sheets/files/data_write.py` (no se ejecuta en nuestra base). Los 26 `B314` de XML subido desaparecieron con `defusedxml`. El conteo creció desde el 29 de noviembre porque REQUIEM Spreadsheet se agregó después. |
| pip-audit / npm audit | 0 / 0 (se corrigieron 2 avisos en herramientas de desarrollo de la interfaz con `npm audit fix`). |
| **Corregido:** XML de archivos subidos | XLSX, ODS y XML 2003 se leen con `defusedxml`: sin entidades ni referencias externas. |
| **Corregido:** script del tema bloqueado por la CSP | Pasó de estar en línea a `/theme-init.js`; la CSP sigue sin `unsafe-inline` y una prueba lo vigila. |
| **Corregido:** avisos que fingían un envío | Sin correo configurado, recuperar contraseña y reenviar la confirmación responden 503 `email.not_configured` (igual para cualquier correo). |
| Nuevo endpoint público | `GET /api/public/capabilities`: solo sí/no por servicio, nunca qué falta. |
| Despliegue de producción en local | Encabezados, cookie `Secure`/`HttpOnly`/`SameSite=Lax`, origen ajeno 403, roles sin `BYPASSRLS`, contenedor no root, solo 80/443 publicados, respaldo y restauración: comprobados. |

### Riesgos conocidos / pendientes
- (Resuelto) El limitador de intentos ahora es compartido en PostgreSQL.
- (Resuelto) IP real detrás de Caddy/nginx. Si pones Cloudflare con proxy delante de Caddy, configura en Caddy `trusted_proxies` con los rangos de Cloudflare para que la IP real llegue.
- Recomendado: activar la verificación en dos pasos en la cuenta que opera la plataforma.
- El registro informa «correo ya usado» (compromiso habitual de usabilidad).
- Producción debe servir frontend y `/api` desde el mismo dominio con HTTPS y `COOKIE_SECURE=true`.

## 2. Controles planificados por fase

### Cuentas
- (Hecho) Verificación de correo y recuperación de contraseña con tokens de un solo uso y caducidad corta.
- (Hecho) 2FA (TOTP) y gestión de sesiones activas.

### Toda tabla nueva de datos de negocio (Fases 3+)
- `organization_id NOT NULL` + RLS con la misma política que las tablas actuales + prueba de aislamiento.

### Archivos subidos — pendiente
- Antivirus/escaneo de contenido si se aceptan más formatos en el futuro.

### Agentes de IA — pendiente
- Worker aislado con límites de CPU/memoria por ejecución cuando las ejecuciones crezcan.
- Presupuesto de gasto del proveedor real por organización (además del límite de ejecuciones) antes de activarlo.

### Integraciones — pendiente
- Rotación de `INTEGRATIONS_ENCRYPTION_KEY` (hoy cambiarla obliga a reconectar).
- Verificación de la app por Google antes de ofrecer Gmail a usuarios externos (permiso restringido).

### Secretos y operación
- Variables de entorno o gestor de secretos del proveedor de hosting; nada en Git.
- Logs estructurados sin datos sensibles; registro de auditoría de acciones importantes.
- Exportación y eliminación de datos de la organización (Fase 2/8); respaldos (Fase 8).

## 3. Reporte de vulnerabilidades

Mientras no exista un canal formal, reporta problemas de seguridad de forma privada al propietario del repositorio
(no mediante issues públicos).
