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
grep -q "No pude dormir la app" <<<"$(booths parar)" # aquí no hay Android: lo dice, no finge
grep -q Apagado <<<"$(booths estado)"
bash "$HOME/.termux/boot/booths" # al reiniciar respeta que lo apagaste
grep -q Apagado <<<"$(booths estado)"
grep -q "abre la app BOOTHS" <<<"$(booths)"
echo "== duerme y despierta la app (con un «am» de mentira)"
mkdir -p "$HOME/falso"
cat > "$HOME/falso/am" <<'AM'
#!/data/data/com.termux/files/usr/bin/sh
echo "$@" >> "$HOME/am.txt"
echo "Starting: Intent { }"
AM
chmod +x "$HOME/falso/am"
grep -q "duerme" <<<"$(PATH="$HOME/falso:$PATH" booths parar)"
PATH="$HOME/falso:$PATH" booths
# Termux también usa «am» para no dormirse: aquí solo interesan las órdenes a la app.
[ "$(grep booths.assistant "$HOME/am.txt")" = "$(printf 'start -n booths.assistant/booths.android.%s\n' Power MainActivity)" ]
echo "== reinstalar conserva los datos"
bash /repo/booths/telefono/instalar.sh >/dev/null
curl -sf "$api/memories" -H "$auth" | grep -q "café solo"
booths parar
echo "Teléfono: todo correcto"
