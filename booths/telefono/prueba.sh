#!/data/data/com.termux/files/usr/bin/bash
# Prueba del instalador dentro de Termux (la ejecuta GitHub Actions en un procesador ARM).
set -euo pipefail
api=http://127.0.0.1:8765/api
bash /repo/booths/telefono/instalar.sh | tee "$HOME/salida.txt"
grep -q "BOOTHS está encendido" "$HOME/salida.txt"
codigo=$(grep -o '[A-Z0-9]\{4\}-[A-Z0-9]\{4\}' "$HOME/salida.txt" | head -n 1)
token=$(curl -sf "$api/pair" -H 'content-type: application/json' -d "{\"code\":\"$codigo\",\"name\":\"Prueba\"}" | sed 's/.*"token":"\([^"]*\)".*/\1/')
auth="authorization: Bearer $token"
curl -sf "$api/chat" -H "$auth" -H 'content-type: application/json' -d '{"text":"recuerda que prefiero el café solo"}' >/dev/null
sleep 3
curl -sf "$api/memories" -H "$auth" | grep -q "café solo"
echo "== se levanta solo si se cae"
pkill -9 -f "booths serve"
sleep 3
for _ in $(seq 40); do curl -sf "$api/health" >/dev/null && break; sleep 1; done
curl -sf "$api/memories" -H "$auth" | grep -q "café solo"
echo "== código, copia, parar y volver"
booths codigo | grep -q "Código de emparejamiento"
booths copia
ls "$HOME"/.booths/backups/*.db >/dev/null
booths parar
booths estado | grep -q Apagado
booths
echo "== reinstalar conserva los datos"
bash /repo/booths/telefono/instalar.sh >/dev/null
curl -sf "$api/memories" -H "$auth" | grep -q "café solo"
booths parar
echo "Teléfono: todo correcto"
