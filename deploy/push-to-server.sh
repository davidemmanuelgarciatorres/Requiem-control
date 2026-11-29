#!/usr/bin/env bash
# Envía el proyecto desde tu Codespace (o tu computadora) a tu servidor y lo instala/actualiza.
# No necesitas dar acceso de GitHub al servidor.
#
# Primera vez:   bash deploy/push-to-server.sh root@IP_DEL_SERVIDOR app.tudominio.mx tu-correo@ejemplo.com
# Actualizar:    bash deploy/push-to-server.sh root@IP_DEL_SERVIDOR
set -euo pipefail
TARGET="${1:?Uso: bash deploy/push-to-server.sh usuario@ip [dominio correo]}"
DOMAIN="${2:-}"
EMAIL="${3:-}"
cd "$(dirname "$0")/.."
DEST="/opt/requiem"
echo "==> Copiando el proyecto a $TARGET:$DEST (sin secretos locales ni dependencias)"
ssh "$TARGET" "mkdir -p $DEST"
tar --exclude=.git --exclude=node_modules --exclude=.venv --exclude='dist*' --exclude=test-results \
    --exclude='.env' --exclude='.env.production' --exclude='backend/.env' --exclude='__pycache__' -czf - . \
  | ssh "$TARGET" "tar -xzf - -C $DEST"
if [ -n "$DOMAIN" ]; then
  ssh -t "$TARGET" "cd $DEST && sudo bash deploy/install.sh $DOMAIN $EMAIL"
else
  ssh -t "$TARGET" "cd $DEST && sudo bash deploy/update.sh"
fi
