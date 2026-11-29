#!/usr/bin/env bash
# Actualiza a la última versión: respalda, reconstruye y aplica migraciones (el servicio «migrate» corre solo).
# Uso: sudo bash deploy/update.sh
set -euo pipefail
cd "$(dirname "$0")/.."
echo "==> Respaldo previo"
bash deploy/backup.sh /var/backups/requiem 14
if [ -d .git ]; then
  echo "==> Código nuevo (git pull)"
  git pull --ff-only
fi
echo "==> Reconstruir y reiniciar"
docker compose ${COMPOSE_FILES:--f docker-compose.prod.yml} --env-file .env.production --profile https up -d --build
docker image prune -f >/dev/null
bash deploy/status.sh
