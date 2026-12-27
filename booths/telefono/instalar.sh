#!/data/data/com.termux/files/usr/bin/bash
# Instala o actualiza el servidor BOOTHS dentro de Termux, en el propio teléfono. Sin root, sin nube y sin cuentas.
# Los datos quedan en ~/.booths, fuera del contenedor: actualizar o reinstalar no los toca.
set -euo pipefail

RAMA="${BOOTHS_RAMA:-claude/dreamy-clarke-b2wetw}"
REPO="https://github.com/davidemmanuelgarciatorres/requiem-control"
FUENTE="${BOOTHS_FUENTE:-$REPO/archive/refs/heads/$RAMA.tar.gz}"
ORDEN="$PREFIX/bin/booths"

fallo() { echo; echo "No se pudo terminar: $1" >&2; exit 1; }

case "${PREFIX:-}" in */com.termux/*) ;; *) fallo "esto se ejecuta dentro de Termux." ;; esac
case "$(uname -m)" in
  aarch64 | x86_64) ;;
  *) fallo "este teléfono usa un procesador de 32 bits ($(uname -m)) y no hay piezas para él." ;;
esac
libre=$(df -Pk "$HOME" | awk 'NR==2 {print $4}')
[ "$libre" -gt 1200000 ] || fallo "hace falta algo más de 1 GB libre."

echo "1/4  Preparando Termux…"
export DEBIAN_FRONTEND=noninteractive
opciones=(-y -o Dpkg::Options::=--force-confold)
pkg upgrade "${opciones[@]}" >/dev/null 2>&1 || fallo "Termux no pudo actualizarse. Revisa la conexión y repite."
pkg install "${opciones[@]}" proot-distro curl procps >/dev/null 2>&1 || fallo "no se pudo instalar proot-distro."

echo "2/4  Descargando Python…"
proot-distro login booths --isolated -- true >/dev/null 2>&1 ||
  proot-distro install python:3.13-slim --name booths || fallo "no se pudo descargar Python."

echo "3/4  Instalando BOOTHS… (puede tardar unos minutos)"
export BOOTHS_SIN_APP=1 # actualizar no duerme la app ni te saca de Termux
if [ -x "$ORDEN" ]; then "$ORDEN" parar >/dev/null 2>&1 || true; fi
proot-distro login booths --isolated -- \
  pip install --quiet --no-cache-dir --disable-pip-version-check --root-user-action=ignore --only-binary=:all: \
  --no-binary=booths-server --upgrade --force-reinstall "booths-server @ $FUENTE#subdirectory=booths/server" ||
  fallo "no se pudo instalar el servidor."

echo "4/4  Creando la orden «booths»…"
mkdir -p "$HOME/.booths" "$HOME/.termux/boot"
chmod 700 "$HOME/.booths"
cat > "$ORDEN.nuevo" <<'ORDEN_BOOTHS'
#!/data/data/com.termux/files/usr/bin/bash
# booths [encender|parar|codigo|estado|copia|registro|actualizar]
DATOS="$HOME/.booths"
REGISTRO="$DATOS/servidor.log"
PID="$DATOS/servidor.pid"
APAGADO="$DATOS/apagado"

# Abre una pantalla de la app. No sirve si la app no está o es anterior a la 0.3.2.
app() {
  [ -z "${BOOTHS_SIN_APP:-}" ] || return 0
  local dice
  dice=$(timeout 15 am start -n "booths.assistant/booths.android.$1" 2>&1) || return 1
  case "$dice" in *Error* | *Exception*) return 1 ;; *Starting*) return 0 ;; *) return 1 ;; esac
}
dentro() {
  proot-distro login booths --isolated --bind "$DATOS:/data" \
    --env BOOTHS_DATA_DIR=/data --env BOOTHS_SCHEDULER_SECONDS=60 --env PYTHONUNBUFFERED=1 -- booths "$@"
}
responde() { curl -sf -m 3 http://127.0.0.1:8765/api/health >/dev/null; }
vigila() { [ -f "$PID" ] && kill -0 "$(cat "$PID")" 2>/dev/null; }

case "${1:-encender}" in
  encender)
    rm -f "$APAGADO"
    if responde; then echo "BOOTHS ya está encendido."; app MainActivity; exit 0; fi
    timeout 5 termux-wake-lock >/dev/null 2>&1 || true
    if ! vigila; then
      : > "$REGISTRO"
      setsid nohup "$0" _vigilar >/dev/null 2>&1 < /dev/null &
    fi
    echo "Encendiendo…"
    for _ in $(seq 60); do responde && break; sleep 1; done
    responde || { echo "No arrancó. Esto dice el registro:"; tail -n 20 "$REGISTRO"; exit 1; }
    echo "BOOTHS está encendido."
    if grep -q "Código de emparejamiento" "$REGISTRO"; then
      echo "En la app escribe la dirección  127.0.0.1:8765"
      grep "Código de emparejamiento" "$REGISTRO" | tail -n 1
    else
      app MainActivity || echo "Ahora abre la app BOOTHS para que despierte."
    fi
    ;;
  _vigilar) # si el servidor se cae, lo levanta
    echo $$ > "$PID"
    while :; do
      dentro serve >> "$REGISTRO" 2>&1
      sleep 5
    done
    ;;
  parar)
    vigila && kill "$(cat "$PID")"
    rm -f "$PID"
    pkill -f "booths serve" || true
    for _ in $(seq 15); do responde || break; sleep 1; done
    timeout 5 termux-wake-unlock >/dev/null 2>&1 || true
    if responde; then echo "No se pudo apagar."; exit 1; fi
    touch "$APAGADO"
    echo "El servidor está apagado."
    if app Power; then echo "La app te dirá en pantalla que duerme: ni escucha ni avisa hasta que escribas  booths"
    else echo "No pude dormir la app: le hace falta la versión 0.3.2. Mientras, ciérrala con «Forzar detención»."; fi
    ;;
  codigo) dentro pair ;;
  copia)
    dentro backup > /dev/null && echo "Copia guardada en $DATOS/backups"
    ;;
  estado) if responde; then echo "Encendido."; else echo "Apagado. Escribe: booths"; fi ;;
  registro) tail -n 40 "$REGISTRO" ;;
  actualizar)
    curl -fsSL "https://raw.githubusercontent.com/davidemmanuelgarciatorres/requiem-control/__RAMA__/booths/telefono/instalar.sh" -o "$DATOS/instalar.sh" &&
      bash "$DATOS/instalar.sh"
    ;;
  *) echo "Uso: booths [encender|parar|codigo|estado|copia|registro|actualizar]"; exit 2 ;;
esac
ORDEN_BOOTHS
sed -i "s|__RAMA__|$RAMA|" "$ORDEN.nuevo"
chmod 755 "$ORDEN.nuevo"
mv "$ORDEN.nuevo" "$ORDEN"
# Solo tiene efecto si instalas el complemento Termux:Boot. Si lo apagaste con «booths parar», reiniciar no lo enciende.
cat > "$HOME/.termux/boot/booths" <<'ARRANQUE'
#!/data/data/com.termux/files/usr/bin/sh
[ -e "$HOME/.booths/apagado" ] && exit
export BOOTHS_SIN_APP=1
exec booths
ARRANQUE
chmod 700 "$HOME/.termux/boot/booths"

echo
"$ORDEN"
echo
echo "Listo. La próxima vez, abre Termux y escribe:  booths"
