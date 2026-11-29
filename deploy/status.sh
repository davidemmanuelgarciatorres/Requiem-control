#!/usr/bin/env bash
# Estado rápido: contenedores, salud de la API y último respaldo.
set -uo pipefail
cd "$(dirname "$0")/.."
docker compose ${COMPOSE_FILES:--f docker-compose.prod.yml} --env-file .env.production --profile https ps --format 'table {{.Service}}\t{{.Status}}'
echo
if curl -fsS http://127.0.0.1:8080/api/health; then echo; echo "API: OK"; else echo "API: NO RESPONDE"; fi
LAST="$(ls -1t /var/backups/requiem/requiem-*.dump 2>/dev/null | head -1)"
echo "Último respaldo: ${LAST:-ninguno todavía}"
