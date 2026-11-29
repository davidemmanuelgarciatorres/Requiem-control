#!/usr/bin/env bash
# Instala REQUIEM CONTROL en un servidor nuevo (Ubuntu/Debian) en un solo paso.
#
# Uso (en el servidor, dentro de la carpeta del proyecto):
#   sudo bash deploy/install.sh app.tudominio.mx tu-correo@ejemplo.com
#
# Hace, en orden:
#   1. Instala Docker si no está.
#   2. Crea .env.production con contraseñas y claves aleatorias (solo la primera vez; nunca lo sobrescribe).
#   3. Abre el firewall (22, 80, 443) si usas ufw.
#   4. Construye y arranca todo con HTTPS automático (Caddy + Let's Encrypt).
#   (COMPOSE_FILES permite añadir archivos de compose propios, p. ej. "-f docker-compose.prod.yml -f mi-override.yml")
#   5. Programa un respaldo diario de la base de datos (14 días) y deja listo deploy/status.sh.
#
# Antes: apunta tu dominio (registro A) a la IP de este servidor; Let's Encrypt lo necesita para el certificado.
set -euo pipefail

DOMAIN="${1:-}"
ADMIN_EMAIL="${2:-}"
if [ -z "$DOMAIN" ] || [ -z "$ADMIN_EMAIL" ]; then
  echo "Uso: sudo bash deploy/install.sh TU_DOMINIO TU_CORREO" >&2
  exit 1
fi
if [ "$DOMAIN" != "localhost" ] && ! [[ "$DOMAIN" =~ ^[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$ ]]; then  # localhost: solo para pruebas
  echo "El dominio «$DOMAIN» no parece válido (ej.: app.tudominio.mx, sin https://)." >&2
  exit 1
fi
if [ "$(id -u)" -ne 0 ]; then
  echo "Ejecuta con sudo." >&2
  exit 1
fi
cd "$(dirname "$0")/.."
ROOT="$(pwd)"

echo "==> 1/5 Docker"
if ! command -v docker >/dev/null 2>&1; then
  curl -fsSL https://get.docker.com | sh
fi
docker compose version >/dev/null

echo "==> 2/5 Configuración (.env.production)"
ENV_FILE="$ROOT/.env.production"
rand() { openssl rand -base64 48 | tr -dc 'A-Za-z0-9' | head -c "${1:-40}"; }
if [ -f "$ENV_FILE" ]; then
  echo "    Ya existe: se conserva tal cual (no se cambian contraseñas)."
else
  FERNET="$(openssl rand -base64 32 | tr '+/' '-_')"
  cat > "$ENV_FILE" <<EOF
# Generado por deploy/install.sh el $(date -u +%Y-%m-%d). NO lo subas a Git. Guarda una copia segura.
ENVIRONMENT=production
DOMAIN=$DOMAIN
POSTGRES_PASSWORD=$(rand)
OWNER_PASSWORD=$(rand)
APP_PASSWORD=$(rand)
COOKIE_SECURE=true
PUBLIC_APP_URL=https://$DOMAIN
ALLOWED_ORIGINS=["https://$DOMAIN"]
INTEGRATIONS_ENCRYPTION_KEY=$FERNET
PLATFORM_ADMIN_EMAILS=$ADMIN_EMAIL

# IA: mock (sin costo) hasta que pongas tu clave de Gemini; luego AI_PROVIDER=gemini y GEMINI_API_KEY=…
AI_PROVIDER=mock
# GEMINI_API_KEY=
AI_GLOBAL_MONTHLY_BUDGET_USD=25

# Correo (recuperar contraseña, invitaciones, avisos). Completa con tu proveedor SMTP.
EMAIL_PROVIDER=none
# EMAIL_PROVIDER=smtp
# SMTP_HOST=
# SMTP_PORT=587
# SMTP_USERNAME=
# SMTP_PASSWORD=
EMAIL_FROM=REQUIEM CONTROL <no-reply@$DOMAIN>

# Cobros: transferencia (SPEI) desde el inicio; Stripe cuando tengas tus claves.
BILLING_PROVIDER=none
# PAYMENT_TRANSFER_BANK=
# PAYMENT_TRANSFER_HOLDER=
# PAYMENT_TRANSFER_CLABE=
# Facturas CFDI con Facturapi (opcional): sk_test_… para ensayar, sk_live_… para facturas reales.
# FACTURAPI_KEY=
USD_MXN_RATE=18.0

# Datos legales (aviso de privacidad y términos)
LEGAL_ENTITY_NAME=
LEGAL_ADDRESS=
LEGAL_CONTACT_EMAIL=$ADMIN_EMAIL
LEGAL_UPDATED_ON=$(date -u +%Y-%m-%d)
EOF
  chmod 600 "$ENV_FILE"
  echo "    Creado con contraseñas aleatorias (permisos 600)."
fi

echo "==> 3/5 Firewall"
if command -v ufw >/dev/null 2>&1; then
  ufw allow 22/tcp >/dev/null && ufw allow 80/tcp >/dev/null && ufw allow 443/tcp >/dev/null
  ufw --force enable >/dev/null || true
  echo "    Puertos 22, 80 y 443 abiertos."
else
  echo "    (sin ufw; revisa el firewall de tu proveedor: 22, 80 y 443)"
fi

echo "==> 4/5 Construir y arrancar (tarda unos minutos la primera vez)"
docker compose ${COMPOSE_FILES:--f docker-compose.prod.yml} --env-file .env.production --profile https up -d --build

echo "==> 5/5 Respaldo diario (02:30, se guardan 14 días en /var/backups/requiem)"
if ! command -v crontab >/dev/null 2>&1; then
  (apt-get update -qq && apt-get install -y -qq cron >/dev/null && systemctl enable --now cron >/dev/null 2>&1) \
    || echo "    No se pudo instalar cron: programa deploy/backup.sh a mano." >&2
fi
CRON_LINE="30 2 * * * cd $ROOT && bash deploy/backup.sh /var/backups/requiem 14 >> /var/log/requiem-backup.log 2>&1"
if command -v crontab >/dev/null 2>&1; then
  ( crontab -l 2>/dev/null | grep -v 'deploy/backup.sh' ; echo "$CRON_LINE" ) | crontab -
fi

echo
echo "Esperando a que la aplicación responda…"
for _ in $(seq 1 60); do
  if curl -fsS http://127.0.0.1:8080/api/health >/dev/null 2>&1; then
    echo "Listo. Abre https://$DOMAIN (el certificado puede tardar 1–2 minutos la primera vez)."
    echo "Crea tu cuenta con $ADMIN_EMAIL: verás «Panel de la plataforma» en Configuración."
    echo "Estado:        sudo bash deploy/status.sh"
    echo "Actualizar:    sudo bash deploy/update.sh"
    exit 0
  fi
  sleep 5
done
echo "La aplicación no respondió a tiempo. Revisa: docker compose -f docker-compose.prod.yml logs --tail 100" >&2
exit 1
