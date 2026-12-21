# D. Reporte de despliegue

Fecha: 2026-12-21. Este documento no contiene secretos: solo nombres de variables, nunca valores.

## 1. Estado actual

**REQUIEM no está publicado en ningún servidor.** No hay VPS ni dominio contratados, y no se activó ningún servicio
de pago. Lo que sí existe y se probó es el paquete de despliegue completo, listo para un VPS con Docker.

| Pieza | Archivo | Estado |
|---|---|---|
| Orquestación | `docker-compose.prod.yml` | Probado completo en local (ver §3) |
| Imagen de la API, el worker y las migraciones | `backend/Dockerfile` (Python 3.13, usuario no root) | Construida y probada |
| Imagen de la página | `frontend/Dockerfile` (compila con Node 22 y sirve con nginx 1.27) + `frontend/nginx.conf` | Construida y probada |
| HTTPS | `deploy/Caddyfile` (Caddy 2.8, certificados de Let's Encrypt renovados solos) | Probado con el certificado interno de Caddy para `localhost`; Let's Encrypt necesita un dominio real |
| Instalación en un paso | `deploy/install.sh` (instala Docker, crea `.env.production` con claves aleatorias y permisos 600, abre 22/80/443, programa el respaldo diario) | Probado en una sesión anterior; sin cambios desde entonces |
| Copia al servidor | `deploy/push-to-server.sh` (no copia secretos locales ni dependencias) | Sin servidor no se puede ejecutar |
| Respaldo y restauración | `deploy/backup.sh`, `deploy/restore.sh` | Probados hoy (ver §3) |
| Estado y actualización | `deploy/status.sh`, `deploy/update.sh` | Sin cambios |

## 2. Arquitectura en producción

```
Internet ──443──▶ Caddy (HTTPS) ──▶ web: nginx (página + encabezados de seguridad)
                                        └─ /api ──▶ api: FastAPI (2 procesos, solo encola trabajo pesado)
                                                     worker: agentes, automatizaciones, avisos
                                                     db: PostgreSQL 16 (solo red interna)
migrate: alembic upgrade head (una vez por despliegue, con el rol dueño)
```

- La base y la API no publican puertos fuera del host. nginx escucha solo en `127.0.0.1:8080`.
- La API se conecta con `requiem_app` (sin superusuario ni `BYPASSRLS`); las migraciones usan `requiem_owner`.
- La app se niega a arrancar en producción sin `COOKIE_SECURE=true`, con orígenes `http://`, con contraseñas de
  desarrollo o sin `PUBLIC_APP_URL` en `https://`.

## 3. Verificación de hoy (despliegue de producción en local)

Se construyeron las cinco imágenes desde cero con los Dockerfiles del repositorio y se levantó todo con
`ENVIRONMENT=production`, Caddy en `https://localhost` y valores desechables.

| Comprobación | Resultado |
|---|---|
| Construcción de las imágenes | Correcta (las imágenes base se descargaron de Docker Hub; un primer intento chocó con su límite de descargas anónimas y funcionó al reintentar) |
| Migraciones | `migrate` terminó con código 0; versión `0030` |
| `GET /api/health` | `{"status":"ok","database":"ok"}` |
| Página y fragmentos | `index.html` con `no-cache`; `/assets/*` con caché de un año `immutable` y gzip (el fragmento principal pesa ~118 KB comprimido) |
| Recorrido en Chromium, escritorio y Pixel 7 | Página pública → registro → panel → recargar (la sesión sigue) → Hojas de cálculo → libro nuevo → `=SUMA(A1:A2)` = 42, se guarda y sigue tras recargar → aviso de privacidad con el responsable → «olvidé mi contraseña» dice que el correo no está disponible |
| Errores de consola | Ninguno (después de corregir el script del tema bloqueado por la CSP; ver reporte C) |
| Desborde horizontal | 0 px en ambos tamaños |
| Memoria en reposo | api ~300 MB, worker ~90 MB, db ~120 MB, Caddy ~55 MB, nginx ~5 MB → cabe en un VPS de 2 GB |
| Respaldo | `backup.sh` generó y verificó un respaldo |
| Restauración | `restore.sh` lo restauró en una base nueva: mismos usuarios, organizaciones y libros, y las 48 políticas RLS |
| Limpieza | Contenedores, volúmenes de prueba y `.env.production` temporal eliminados |

Encontrado durante la prueba: la primera vez la migración no arrancó porque el archivo de prueba tenía
`ALLOWED_ORIGINS` sin formato de lista. El error fue de mi archivo de prueba, no del producto: `install.sh` y
`.env.production.example` ya usan el formato correcto (`["https://…"]`).

## 4. Variables de configuración (solo nombres)

| Grupo | Variables | Obligatoria |
|---|---|---|
| Base | `ENVIRONMENT`, `POSTGRES_PASSWORD`, `OWNER_PASSWORD`, `APP_PASSWORD`, `COOKIE_SECURE`, `PUBLIC_APP_URL`, `ALLOWED_ORIGINS`, `DOMAIN` | Sí (`install.sh` las genera) |
| Cifrado | `INTEGRATIONS_ENCRYPTION_KEY` (2FA y Google) | Sí (`install.sh` la genera); guárdala fuera del servidor |
| Operación | `PLATFORM_ADMIN_EMAILS` | Sí, para el panel interno |
| Correo | `EMAIL_PROVIDER`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_STARTTLS`, `EMAIL_FROM` | Indispensable para abrir al público |
| Legal | `LEGAL_ENTITY_NAME`, `LEGAL_ADDRESS`, `LEGAL_CONTACT_EMAIL`, `LEGAL_UPDATED_ON` | Indispensable para abrir al público |
| IA | `AI_PROVIDER`, `GEMINI_API_KEY` o `ANTHROPIC_API_KEY`, `AI_GLOBAL_MONTHLY_BUDGET_USD`, `AI_CACHE_TTL_SECONDS`, `AI_ORG_CALLS_PER_MINUTE`, `AI_COOLDOWN_SECONDS` | Opcional (sin clave: IA simulada y etiquetada) |
| Google | `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GOOGLE_OAUTH_REDIRECT_URI` | Opcional |
| Cobros | `PAYMENT_TRANSFER_BANK`, `PAYMENT_TRANSFER_HOLDER`, `PAYMENT_TRANSFER_CLABE`; o `BILLING_PROVIDER=stripe` + `STRIPE_*`; `USD_MXN_RATE` | Opcional (sin ellos Premium aparece como «próximamente») |
| Facturas | `FACTURAPI_KEY`, `INVOICE_PRODUCT_KEY` | Opcional |

`.env.production` vive solo en el servidor (permisos 600) y está en `.gitignore`. Ningún valor real está en el
repositorio ni en este documento.

## 5. Pasos para publicar (cuando autorices el gasto)

1. Contratar un VPS con Ubuntu 22.04/24.04 (2 GB de RAM bastan) y un dominio; crear un registro **A** hacia la IP.
2. `bash deploy/push-to-server.sh root@IP_DEL_SERVIDOR app.tudominio.mx tu-correo@ejemplo.com`.
3. En el servidor, completar en `/opt/requiem/.env.production` el correo SMTP y los datos `LEGAL_*`; actualizar.
4. Registrarte con el correo de `PLATFORM_ADMIN_EMAILS`, confirmarlo y activar la 2FA.
5. Probar con tu propio correo «¿Olvidaste tu contraseña?» y una invitación.
6. Programar la copia del respaldo fuera del servidor y un monitor externo de `https://tu-dominio/api/health`.

Los detalles y precios aproximados están en [`DEPLOYMENT.md`](../DEPLOYMENT.md).

## 6. Actualizar y revertir

- **Actualizar**: `bash deploy/push-to-server.sh root@IP` hace un respaldo, copia el código, migra y reinicia.
- **Revertir**: volver a publicar la versión anterior del repositorio con el mismo comando. Las migraciones son
  aditivas; si una versión nueva hubiera migrado la base, restaura el respaldo previo **en una base nueva** con
  `deploy/restore.sh` y cambia `DATABASE_URL` (nunca se sobrescribe la base en uso).

## 7. Pendiente para el despliegue real

- Contratar VPS y dominio (tiene costo; requiere tu autorización).
- Correo SMTP con dominio verificado (SPF/DKIM).
- Datos legales y revisión de un abogado.
- Copia del respaldo fuera del servidor y monitor de salud.
- Prueba real de cada servicio externo al conectarlo.
