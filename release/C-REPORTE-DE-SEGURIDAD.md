# C. Reporte de seguridad del lanzamiento

Fecha: 2026-12-21 · Alcance: todo el repositorio (servidor FastAPI, base PostgreSQL, interfaz React, despliegue con
Docker, nginx y Caddy). El detalle de cada control está en [`SECURITY.md`](../SECURITY.md); aquí va lo que se
revisó y cambió en la misión de lanzamiento.

## 1. Herramientas ejecutadas (resultados reales de esta revisión)

| Revisión | Resultado |
|---|---|
| `bandit -ll` (servidor) | 9 avisos de severidad media y confianza baja, todos `B608` (SQL armado con texto). Revisados uno por uno: en `sheets/ops.py` el texto variable es `row`/`col` de una constante del código y los valores van como parámetros; en `sheets/files/data_write.py` es el archivo `.sql` que se **descarga** (no se ejecuta en nuestra base), con identificadores y literales escapados y probado en SQLite y PostgreSQL. Antes de esta revisión había además 26 avisos `B314` (XML de archivos subidos): **eliminados** al pasar todo por `defusedxml` |
| `pip-audit` (dependencias del servidor, versiones fijadas) | 0 vulnerabilidades conocidas |
| `npm audit` (interfaz) | Antes: 2 en herramientas de desarrollo (`cross-spawn`, crítica, solo Windows; `minimatch`, baja). **Corregidas** con `npm audit fix` (sin cambiar `package.json`). Ahora: 0. Solo producción (`--omit=dev`): 0 antes y después |
| Búsqueda de secretos en los archivos versionados | Ninguno. Solo `.env.example` y `.env.production.example` (sin valores reales) |
| Pruebas automáticas de seguridad | Barrido de todas las rutas (sesión, CSRF, entradas basura nunca dan 500), barrido de aislamiento entre organizaciones, RLS probado en SQL directo; ver `release/A-REPORTE-DE-LANZAMIENTO.md` para los conteos |

## 2. Cambios de seguridad hechos en esta misión

| Cambio | Por qué | Prueba |
|---|---|---|
| El XML de los archivos subidos (XLSX, ODS, XML de Excel 2003) se lee con `defusedxml` (`app/sheets/files/safe_xml.py`); openpyxl también lo usa al estar instalado | Rechaza declaraciones de entidades y referencias externas (expansión exponencial, XXE). Antes dependía solo de los límites de expat | `test_uploaded_xml_with_entity_declarations_is_refused`: una bomba de entidades en XML 2003 y dentro de un XLSX → 422 `import.*`, nunca 500 |
| La nota de configuración del proveedor de IA solo la ve quien administra (`org.update`) | Mostraba a cualquier miembro qué variable del servidor faltaba | `test_provider_configuration_note_is_only_for_admins` |
| Nuevo `GET /api/public/capabilities`, público | La página pública necesita saber qué funciona; devuelve **solo sí/no** (Google, IA real, correo, contacto, pagos), nunca qué falta ni cómo está configurado | `test_public_capabilities_say_only_whether_services_work` + barrido de rutas públicas |
| «Olvidé mi contraseña» y «reenviar verificación» responden 503 `email.not_configured` cuando el servidor no envía correos | Antes decía que había enviado un enlace. La respuesta es la misma para cualquier correo, así que no revela qué cuentas existen | `test_without_email_the_app_says_so_instead_of_pretending` |
| La creación de la organización reintenta si el identificador aleatorio choca | Con RLS no se ven las demás organizaciones; un choque daba 500 al registrarse (visto en e2e) | `test_register_retries_when_the_random_org_id_collides` |
| Texto público corregido: las contraseñas se guardan con **hash** (Argon2id), no «cifradas» | Exactitud de lo que se promete | Vitest de la página pública |
| El script que aplica el tema antes de pintar pasó de estar en línea en `index.html` a un archivo propio (`/theme-init.js`) | La CSP de producción (`script-src 'self'`) lo bloqueaba: error en consola y destello oscuro con el tema claro. No se relajó la CSP (nada de `'unsafe-inline'`). Las pruebas e2e no lo veían porque `vite preview` no envía CSP; se encontró al probar el despliegue completo | `src/test/contentSecurity.test.ts`: falla si `index.html` vuelve a tener un script en línea o un manejador `on…=`, y si alguna CSP de nginx deja de ser `script-src 'self'` |

## 2.1 Verificación con el despliegue de producción (local, 2026-12-21)

Se levantó `docker-compose.prod.yml` completo (perfil `https`: Caddy con certificado interno para `localhost`, nginx,
API, worker, migraciones y PostgreSQL) con `ENVIRONMENT=production` y valores desechables, y se revisó con `curl` y
con Chromium (escritorio y Pixel 7):

| Control | Observado |
|---|---|
| Encabezados de la página | `Content-Security-Policy` (sin `unsafe-inline` en scripts, `frame-ancestors 'none'`), `Strict-Transport-Security: max-age=31536000; includeSubDomains`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, `Permissions-Policy` sin cámara/micrófono/ubicación/pago; nginx sin versión |
| HTTP → HTTPS | `308` a `https://` |
| Cookie de sesión | `rc_session`: `Secure`, `HttpOnly`, `SameSite=Lax`; la sesión sobrevive a recargar |
| Origen ajeno | `POST /api/auth/login` con `Origin: https://evil.example` → `403 request.origin_forbidden` |
| Sin correo configurado | `POST /api/auth/password/forgot` → `503 email.not_configured`; la pantalla lo dice y desactiva el botón |
| Capacidades públicas | `{"google":false,"ai":false,"email":false,"contact":false,"payments":false}`: solo sí/no |
| Roles de la base | `requiem_owner` y `requiem_app` sin superusuario y sin `BYPASSRLS`; 48 políticas RLS |
| Contenedor de la API | usuario `requiem` (uid 10001), no root |
| Puertos publicados | solo 80/443 (Caddy) y `127.0.0.1:8080` (nginx); la base y la API no salen del host |
| Consola del navegador | sin errores tras la corrección del script del tema (el único 401 es la consulta anónima de sesión en la página pública) |
| Respaldo y restauración | `deploy/backup.sh` (verificado con `pg_restore --list`) y `deploy/restore.sh` en una base **nueva**: mismos conteos y las 48 políticas |

Al terminar se eliminaron los contenedores, los volúmenes de prueba y el archivo `.env.production` temporal; nunca se
versionó ni se imprimió.

## 3. Estado de las áreas que pide la misión

| Área | Estado | Dónde se prueba |
|---|---|---|
| Autenticación | Argon2id, sesiones en cookie `HttpOnly`/`SameSite=Lax`/`Secure` en producción, rotación al entrar, límites por IP y por cuenta, 2FA TOTP opcional | `test_auth.py`, `test_accounts.py`, pruebas de 2FA y de límites de intentos, e2e |
| Autorización en el servidor | `require_permission` en cada ruta; rangos; nadie gestiona a alguien de rango mayor | `test_permissions.py`, `test_route_sweep.py` |
| Aislamiento entre organizaciones | RLS en PostgreSQL con un rol sin `BYPASSRLS` + organización activa tomada de la sesión, nunca del cliente | `test_isolation_sweep.py` y pruebas por módulo |
| Validación de la API | Pydantic con `extra="forbid"`, longitudes, nulos rechazados, 422 en vez de 500 | barrido de rutas |
| Archivos subidos | Formato por contenido, sin macros, anti zip-bomb, límites, XML sin entidades | pruebas de ingestión y de Spreadsheet |
| Secretos | Solo variables de entorno del servidor; nunca en el navegador ni en respuestas | búsqueda en el paquete compilado + pruebas |
| Sesiones | Cierre en el servidor, expiración, lista de sesiones abiertas | pytest + e2e |
| Integraciones | OAuth con PKCE y `state` de un solo uso, tokens cifrados, solo lectura (Gmail: solo borradores tras aprobar) | pytest con Google simulado |
| Acciones de la IA | Solo propuestas; una persona aprueba; idempotencia; las cifras las calcula el servidor | `test_agents.py`, `test_reality*.py` |
| Límites del plan | En el servidor (402), nunca solo en la interfaz | pytest |
| Auditoría | `audit_logs` de solo anexado | pytest |

## 4. Riesgos que quedan (para revisión humana)

1. **Ningún servicio externo se probó en vivo** (Google, Stripe, Gemini/Claude, Facturapi, SMTP): todo se probó con
   simulaciones fieles a sus documentos. Hay que hacer una prueba real con cada uno al conectarlo.
2. **Plantillas legales sin revisión de abogado** (aviso de privacidad y términos).
3. Gmail para personas externas exige la **verificación de la app por Google** (permiso restringido).
4. Rotar `INTEGRATIONS_ENCRYPTION_KEY` obliga hoy a reconectar las integraciones.
5. Si se pone Cloudflare con proxy delante de Caddy, hay que configurar `trusted_proxies` para conservar la IP real.
6. Recomendado: activar la verificación en dos pasos en la cuenta que opera la plataforma.
7. No hay antivirus de archivos: no hace falta mientras solo se acepten hojas de cálculo y CSV validados por
   contenido; habría que agregarlo si se aceptan otros formatos.

No se inventaron certificaciones ni cumplimientos: REQUIEM no tiene hoy ninguna certificación (ISO, SOC 2, etc.).
