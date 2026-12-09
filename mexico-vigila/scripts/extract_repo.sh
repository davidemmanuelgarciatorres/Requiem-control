#!/usr/bin/env bash
# Extrae la carpeta mexico-vigila/ (con su historial) a un repositorio independiente en ../mexico-vigila-repo.
# No publica nada: el envío a GitHub lo decide una persona con la cuenta confirmada.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
top="$(git -C "$here" rev-parse --show-toplevel)"
prefix="$(realpath --relative-to="$top" "$here")"
dest="${1:-$top/../mexico-vigila-repo}"
if [ "$prefix" = "." ]; then echo "Ya es un repositorio independiente."; exit 0; fi
git -C "$top" subtree split --prefix="$prefix" -b mexico-vigila-export
git init -q -b main "$dest"
git -C "$dest" pull -q "$top" mexico-vigila-export
git -C "$top" branch -D mexico-vigila-export >/dev/null
echo "Repositorio creado en $dest. Revise con: bash $dest/scripts/check_secrets.sh"
