# Publicar REQUIEM CONTROL (producción)

Nada de esto se ha contratado ni activado. Cada paso con costo requiere tu autorización.

## 1. Qué se publica

| Servicio | Qué hace | Imagen |
|---|---|---|
| `web` | Página (React) servida por nginx con encabezados de seguridad; reenvía `/api` a la API (mismo dominio) | `frontend/Dockerfile` |
| `api` | FastAPI; `EXECUTION_MODE=worker` (solo encola) | `backend/Dockerfile` |
| `worker` | Ejecuta agentes, automatizaciones y recupera ejecuciones interrumpidas (`python -m app.worker`) | `backend/Dockerfile` |
| `migrate` | `alembic upgrade head` con el rol dueño (una vez por despliegue) | `backend/Dockerfile` |
| `db` | PostgreSQL 16 con dos roles: `requiem_owner` (migraciones) y `requiem_app` (sin superusuario ni BYPASSRLS) | `postgres:16-alpine` |

Todo está en `docker-compose.prod.yml` y se probó completo con Docker en desarrollo: compilación, migraciones, página,
API, CSP en un navegador real, cookie `Secure`, rechazo de orígenes ajenos, roles sin privilegios, usuario no-root,
respaldo y restauración.

## 2. Opciones de hosting (precios aproximados; verifícalos al contratar)

| Opción | Costo aprox. | Para quién |
|---|---|---|
| **VPS con Docker** (Hetzner, DigitalOcean, Linode…) + `docker compose` | US$5–12/mes + dominio | Lo más económico y simple de operar con este repositorio |
| **Render**: sitio estático + web service + background worker + PostgreSQL | US$7 por servicio de pago + base de datos | Sin administrar servidores |
| Base de datos administrada (Neon, Supabase, Render) | Capa gratuita con límites; de pago al crecer | Respaldos automáticos del proveedor |
| Dominio (`.mx` o `.com`) | US$10–25/año | Obligatorio para HTTPS y Google/Stripe |

HTTPS es obligatorio: la app se niega a arrancar en producción sin `COOKIE_SECURE=true`, con orígenes `http://` o con
contraseñas de desarrollo. En un VPS pon delante Caddy o Cloudflare (certificados gratis).

## 3. Instalación en un paso (VPS con Docker) — recomendado

**Antes:** contrata un VPS con Ubuntu 22.04/24.04 (2 GB de RAM bastan para empezar) y un dominio. En el panel de tu
dominio crea un registro **A** que apunte (p. ej. `app.tudominio.mx`) a la IP del servidor.

**Desde tu Codespace** (no necesitas computadora ni dar acceso de GitHub al servidor):
```
bash deploy/push-to-server.sh root@IP_DEL_SERVIDOR app.tudominio.mx tu-correo@ejemplo.com
```
Eso copia el proyecto a `/opt/requiem` y ejecuta `deploy/install.sh`, que:
1. instala Docker si falta;
2. crea `.env.production` con contraseñas y claves aleatorias (permisos 600; nunca lo sobrescribe);
3. abre los puertos 22, 80 y 443;
4. construye y arranca todo con **HTTPS automático** (Caddy + Let's Encrypt, renovación sola);
5. programa un respaldo diario (14 días en `/var/backups/requiem`).

Al terminar abre `https://app.tudominio.mx`, crea tu cuenta con el correo que diste: verás el **Panel de la
plataforma** en Configuración.

- **Actualizar** a una versión nueva: `bash deploy/push-to-server.sh root@IP_DEL_SERVIDOR` (respalda primero).
- **Estado** (en el servidor): `sudo bash /opt/requiem/deploy/status.sh`.
- Para activar IA, correo, transferencias o Stripe edita `/opt/requiem/.env.production` y vuelve a actualizar.

Probado de punta a punta (instalación, HTTPS con Caddy, modo producción, respaldo y estado).

## 4. Cobros por transferencia (SPEI) — para empezar a cobrar ya
1. En `/opt/requiem/.env.production` agrega los datos de TU cuenta (los verán tus clientes al pagar):
   ```
   PAYMENT_TRANSFER_BANK=Nombre de tu banco
   PAYMENT_TRANSFER_HOLDER=Nombre del titular
   PAYMENT_TRANSFER_CLABE=tu CLABE de 18 dígitos
   ```
   La app valida el dígito de control de la CLABE; si está mal, no ofrece el pago.
2. Actualiza (`deploy/push-to-server.sh root@IP`). En **Configuración → Plan** aparece «Pagar por transferencia»:
   el cliente elige 1, 3, 6 (−5 %) o 12 meses (−10 %) y recibe monto exacto + referencia única.
3. Cuando veas el depósito en tu banco con esa referencia, entra a **Configuración → Panel de la plataforma** y
   pulsa **Confirmar depósito**. Premium se activa hasta la fecha pagada (se suman meses si ya tenía) y se le
   avisa por correo. Al vencer, vuelve sola a Gratis. Nunca se cobra nada automáticamente.
4. Si emites factura, actívala con Facturapi (sección 4.a) o hazla desde tu proveedor con el monto confirmado.

## 4.a Facturas CFDI con Facturapi (opcional, apagado hasta que pongas tu llave)
La app ya está lista para facturar los pagos confirmados; mientras no exista `FACTURAPI_KEY` no se ofrece factura y
no se llama a ningún servicio. Para activarla:
1. Crea tu cuenta en Facturapi (revisa sus precios al contratar). En su panel captura tus datos fiscales de emisor y
   sube tu **CSD** (certificado de sello digital del SAT, archivos `.cer` y `.key` con su contraseña). Eso se hace en
   Facturapi, nunca en esta app.
2. Copia la llave **de prueba** (`sk_test_…`) a `/opt/requiem/.env.production` como `FACTURAPI_KEY=` y actualiza.
   En **Estado del sistema** verás «Facturación: modo de prueba».
3. Ensaya: un cliente captura sus datos en **Configuración → Plan y uso → Datos para tu factura**; confirmas su pago
   en el panel y pulsas **Emitir factura** (siempre pide confirmación). En modo de prueba no se timbra ante el SAT.
4. Con tu contador confirma la clave de producto (`INVOICE_PRODUCT_KEY`, por omisión 81112106), que el precio de
   $400 incluye IVA (así se factura) y si te toca alguna retención según tu régimen. Después cambia a la llave real
   (`sk_live_…`): las facturas se timbran ante el SAT y Facturapi envía el PDF y el XML al correo del cliente.
- Nunca se emite una factura sola: es un botón tuyo por cada pago confirmado. Pulsarlo dos veces no la duplica, y si
  Facturapi la rechaza (p. ej. RFC o código postal que no coinciden con el SAT) verás el motivo para corregir y
  reintentar.

## 4.b Cobros con Stripe (Premium MXN $400/mes)
1. Crea tu cuenta en stripe.com (México). Trabaja primero en **modo de prueba**: no mueve dinero.
2. Productos → crea “REQUIEM Premium” con precio **recurrente mensual de 400 MXN**. Copia el ID del precio (`price_…`).
3. Desarrolladores → Claves API: copia la clave secreta de prueba (`sk_test_…`).
4. Desarrolladores → Webhooks → Agregar endpoint: `https://tu-dominio/api/billing/webhook/stripe` con los eventos
   `checkout.session.completed`, `customer.subscription.created`, `customer.subscription.updated`,
   `customer.subscription.deleted`, `invoice.payment_failed`. Copia el secreto de firma (`whsec_…`).
5. Configuración → Portal de clientes: activa cancelar suscripción y actualizar método de pago.
6. En `.env.production`: `BILLING_PROVIDER=stripe`, `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `STRIPE_PRICE_PREMIUM`.
7. Prueba con la tarjeta de prueba de Stripe `4242 4242 4242 4242`. Cuando todo funcione, repite con las claves reales.

Stripe cobra una comisión por transacción (consulta su tarifa vigente para México). REQUIEM nunca ve ni guarda datos de
tarjetas: el pago ocurre en la página de Stripe y el plan solo cambia con un webhook firmado y verificado.

El precio Premium se muestra también como **referencia aproximada en dólares** (`USD_MXN_RATE`, pesos por dólar;
vacío = no mostrar). Es solo informativo: el cobro se hace en MXN. Si quieres cobrar en dólares a clientes de fuera,
Stripe permite agregar a tu precio una opción en USD (`currency_options`).

## 4.1 IA: modelos, enrutamiento y costos
- **Modelos por plan** (tabla `plans`, columna `features`): `ai_model_simple` y `ai_model_complex`.
  Gratis: `gemini-2.5-flash-lite` en ambos. Premium: `gemini-2.5-flash-lite` (simple) y `gemini-2.5-flash` (compleja).
  El enrutador (`app/ai_gateway.py`) clasifica cada tarea y **nunca usa un modelo fuera de esos dos**.
  Para usar Claude Sonnet: pon `ANTHROPIC_API_KEY` y cambia `ai_model_complex` a `claude-sonnet-5-5`.
- **Presupuestos**: `ai_monthly_budget_usd` por plan (Gratis 0.50, Premium 8.00) y `AI_GLOBAL_MONTHLY_BUDGET_USD`
  para todo el servidor. Al alcanzarlos se responde con el motor automático **sin llamar al proveedor**.
- **Contabilidad**: cada llamada queda en `ai_usage_events` (tokens, costo, organización, agente). Los costos se
  calculan a **precio de lista aunque uses la capa gratuita** de Gemini, para no suponer cuotas ilimitadas.
- **Protecciones**: caché de 10 min por organización, máximo de llamadas por minuto por organización y pausa
  automática del proveedor si responde 429 (cuota agotada). No se cambia solo a otro proveedor de pago.
- **Límites mensuales** (también en `plans`): columnas `max_monthly_executions` y `max_members`, y en `features`
  `max_assistant_questions`, `max_imports`, `max_exports`, `max_automations`. Se cambian con un `UPDATE`.
- **Consulta del consumo**: Configuración → Estado del sistema (propietario/colíder).

## 4.2 Seguridad y operación
- `INTEGRATIONS_ENCRYPTION_KEY` (clave Fernet) es necesaria para la verificación en dos pasos y para Google.
  Guárdala en un lugar seguro: si se pierde, quien tenga 2FA tendrá que entrar con un código de recuperación.
- `PLATFORM_ADMIN_EMAILS`: correos que verán el panel interno (`/platform`) para revisar organizaciones, confirmar
  depósitos, asignar planes a mano y ver las métricas (visitas anónimas, cuentas nuevas, Premium activo).
  **El correo debe estar verificado.** Regístrate primero en tu página con ese correo y confírmalo con el enlace que
  te llega; si aún no configuraste el correo saliente, verifícalo desde el servidor:
  ```
  cd /opt/requiem && docker compose -f docker-compose.prod.yml exec api python -m app.admin_cli verify-email tu@correo.com
  ```
  Solo verifica una cuenta que tú creaste: si al registrarte te dijo «correo ya usado», alguien se adelantó; no la
  verifiques y escríbeme. Recomendado: activa la verificación en dos pasos en esa cuenta (Configuración → Seguridad).
- Si pones Cloudflare con proxy (nube naranja) delante, agrega sus rangos en `trusted_proxies` de Caddy para que
  la app vea la IP real de cada visitante (los límites de intentos dependen de ella).
- Prueba de carga (solo contra una copia de prueba; crea cuentas): `backend/.venv/bin/python scripts/load_test.py`.
  Resultados de la última corrida en `SECURITY.md`.
- El `worker` además termina las pruebas Premium vencidas y envía avisos al 80 % de uso (requiere correo SMTP).
- CI: `.github/workflows/ci.yml` corre lint, tipos y pruebas en cada cambio (minutos gratuitos de GitHub).

## 5. Google en producción
Agrega en tu cliente OAuth el origen `https://tu-dominio` y la redirección
`https://tu-dominio/api/integrations/google/callback`. Para ofrecer Gmail a clientes externos, Google exige verificar la
app (permisos “restringidos”); mientras tanto funciona con los usuarios de prueba que registres.

## 5.1 Correo saliente
Sin correo no funcionan la recuperación de contraseña, la confirmación de correo ni las invitaciones
(la app lo indica en Estado del sistema y responde «no disponible» en lugar de fingir que envió).
1. Crea una cuenta en un proveedor SMTP (Brevo, Resend, Amazon SES o Mailgun tienen planes gratuitos con límites).
2. Verifica tu dominio (registros SPF/DKIM que te indique el proveedor) para que los correos no lleguen a spam.
3. Completa `EMAIL_PROVIDER=smtp`, `SMTP_*` y `EMAIL_FROM` en `.env.production` y reinicia `api`.
4. Prueba «¿Olvidaste tu contraseña?» con tu propio correo.

## 5.2 Aviso de privacidad y términos
La app publica `/privacy` y `/terms` con plantillas. Completa `LEGAL_ENTITY_NAME`, `LEGAL_ADDRESS`,
`LEGAL_CONTACT_EMAIL` y `LEGAL_UPDATED_ON`; mientras falten, las páginas muestran marcadores como `[RAZÓN SOCIAL]`.
**Las plantillas no son asesoría legal: haz que un abogado las revise antes de lanzar.**

## 6. Respaldos
- `deploy/backup.sh /ruta/respaldos 30` — respaldo comprimido, verificado y con retención de 30 días.
- Prográmalo cada noche (cron) y copia los archivos **fuera del servidor** (contienen datos de clientes).
- Ensaya la restauración cada mes: `deploy/restore.sh archivo.dump requiem_restore` (restaura en una base nueva).

## 7. Monitoreo
- Salud: `GET https://tu-dominio/api/health` (incluye la base de datos). Configura un monitor externo (hay gratuitos).
- Registros: `docker compose -f docker-compose.prod.yml logs -f api worker`.
- Los errores del servidor se registran sin datos sensibles; el cliente solo recibe un mensaje genérico.

## 8. Lista de verificación antes de lanzar
- [ ] HTTPS en el dominio; `COOKIE_SECURE=true`; `ENVIRONMENT=production` (la app valida lo demás al arrancar).
- [ ] Contraseñas de base de datos únicas; `.env.production` fuera de Git y con permisos restringidos.
- [ ] Stripe en modo real solo después de probar el flujo completo en modo de prueba.
- [ ] Respaldos nocturnos funcionando y una restauración ensayada.
- [ ] Monitor de `/api/health` y correo de alerta.
- [ ] Tu correo de `PLATFORM_ADMIN_EMAILS` registrado y verificado; 2FA activada en esa cuenta.
- [ ] Revisión de Estado del sistema (IA, Google, cobros, worker, correo, textos legales).
- [ ] Correo SMTP con dominio verificado; recuperación de contraseña probada.
- [ ] Datos `LEGAL_*` completos y plantillas de aviso de privacidad y términos revisadas por un abogado.
