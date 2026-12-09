#!/usr/bin/env bash
# Revisión previa a publicar: busca secretos, llaves, bases de datos y evidencias que no deben subirse.
# Uso: bash scripts/check_secrets.sh   (desde la raíz de mexico-vigila). Devuelve código 1 si encuentra algo.
set -euo pipefail
cd "$(dirname "$0")/.."
status=0
files=$(git ls-files . 2>/dev/null || find . -type f -not -path "*/node_modules/*" -not -path "*/.venv/*")

echo "1) Archivos que nunca deben versionarse"
bad=$(echo "$files" | grep -E '(^|/)(\.env|.*\.key|.*\.pem|.*\.p12|.*\.sqlite3?|.*\.db|dev-encryption\.key)$|(^|/)var/|evidencias/' | grep -v '\.env\.example$' || true)
if [ -n "$bad" ]; then echo "  ✗ $bad"; status=1; else echo "  ✓ ninguno"; fi

echo "2) Patrones de credenciales en el contenido"
pat='(sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----|xox[baprs]-[A-Za-z0-9-]{10,}|AIza[0-9A-Za-z_-]{35})'
hits=$(echo "$files" | grep -vE '\.(png|jpg|geojson|lock)$|package-lock\.json|check_secrets\.sh' | xargs -r grep -nEI "$pat" 2>/dev/null || true)
if [ -n "$hits" ]; then echo "$hits"; status=1; else echo "  ✓ ninguno"; fi

echo "3) Claves Fernet escritas en archivos (MV_ENCRYPTION_KEY=...)"
hits=$(echo "$files" | xargs -r grep -nEI 'MV_ENCRYPTION_KEY=[A-Za-z0-9_-]{40,}=' 2>/dev/null || true)
if [ -n "$hits" ]; then echo "$hits"; status=1; else echo "  ✓ ninguno"; fi

echo "4) Datos de demostración marcados como ficticios"
if grep -q "FICTICIOS" data/demo/incidencia_estatal_demo.csv; then echo "  ✓ etiquetados"; else echo "  ✗ sin etiqueta"; status=1; fi

exit $status
