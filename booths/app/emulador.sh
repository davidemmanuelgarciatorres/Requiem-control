#!/usr/bin/env bash
# Prueba BOOTHS en un Android ya arrancado (adb): permisos reales, app de música de mentira y servidor sin IA en este equipo.
set -euo pipefail
cd "$(dirname "$0")"
PY=${BOOTHS_PYTHON:-python3}
DATOS=$(mktemp -d); export BOOTHS_DATA_DIR=$DATOS BOOTHS_PORT=8765
servidor() { exec "$PY" -m booths.cli serve >>"$DATOS/servidor.log" 2>&1; }
responde() { curl -sf -m 3 "http://127.0.0.1:$1/api/health" >/dev/null; }
servidor &
PROCESOS=($!)
# Otro servidor, este con un Gemini de mentira que habla su mismo protocolo: para la voz propia y las pláticas.
"$PY" ../server/tests/fake_live.py 8799 >"$DATOS/gemini.log" 2>&1 &
PROCESOS+=($!)
export GEMINI_API_KEY=prueba-de-mentira BOOTHS_GEMINI_LIVE_URL=ws://127.0.0.1:8799/live BOOTHS_GEMINI_BASE_URL=http://127.0.0.1:8800/v1beta/openai
BOOTHS_DATA_DIR=$DATOS/platica BOOTHS_PORT=8766 "$PY" -m booths.cli serve >"$DATOS/platica.log" 2>&1 &
PROCESOS+=($!)
terminar() {
  kill "${PROCESOS[@]}" || true
  [ ! -e "$DATOS/segundo.pid" ] || kill "$(cat "$DATOS/segundo.pid")" || true
  tail -n 20 "$DATOS/platica.log" "$DATOS/gemini.log"
  echo "-- lo que entendió y respondió el servidor"
  "$PY" - "$DATOS" <<'FIN' || true
import glob, sqlite3, sys
for f in glob.glob(sys.argv[1] + "/*.db"):
    db = sqlite3.connect(f)
    for q in ("SELECT role, created_at, text FROM messages", "SELECT tool, status, created_at, finished_at, input, result FROM actions"):
        for row in db.execute(q):
            print(*row, sep=" | ")
FIN
  adb logcat -d -s booths prueba AndroidRuntime | tail -n 80
}
trap terminar EXIT
for puerto in 8765 8766; do for _ in $(seq 60); do responde "$puerto" && break; sleep 0.5; done; done
CODIGO=$("$PY" -m booths.cli pair | grep -oE '[A-Z0-9]{4}-[A-Z0-9]{4}' | head -n 1)
CODIGO_PLATICA=$(BOOTHS_DATA_DIR=$DATOS/platica "$PY" -m booths.cli pair | grep -oE '[A-Z0-9]{4}-[A-Z0-9]{4}' | head -n 1)

P=booths.assistant
adb install -r -g android/build/outputs/apk/debug/android-debug.apk
adb install -r android/build/outputs/apk/androidTest/debug/android-debug-androidTest.apk
adb install -r prueba/build/outputs/apk/debug/prueba-debug.apk
adb reverse tcp:8765 tcp:8765
adb reverse tcp:8766 tcp:8766
adb shell cmd notification allow_listener $P/booths.android.MediaAccess
adb shell settings put system screen_off_timeout 1800000

apagar_pantalla() { sleep "$1"; adb shell input keyevent KEYCODE_SLEEP; }
parar_y_encender() { # lo mismo que «booths parar» y «booths» en Termux
  sleep "$1"
  kill "${PROCESOS[0]}"
  while responde 8765; do sleep 0.5; done
  adb reverse --remove tcp:8765 # si no, adb seguiría abriendo la puerta
  adb shell am start -n $P/booths.android.Power
  sleep 20
  servidor &
  echo $! >"$DATOS/segundo.pid"
  until responde 8765; do sleep 0.5; done
  adb reverse tcp:8765 tcp:8765
  adb shell am start -n $P/booths.android.MainActivity
}
probar() { # nombre de la prueba [función a mitad y sus argumentos]
  echo "== $1"
  adb shell input keyevent KEYCODE_WAKEUP # la prueba anterior pudo dejar la pantalla apagada
  adb shell wm dismiss-keyguard
  # Al arrancar la prueba Android reinicia la app: la accesibilidad se activa después, como haría el usuario.
  adb shell settings delete secure enabled_accessibility_services
  ( sleep 5
    adb shell settings put secure enabled_accessibility_services $P/booths.android.Hands
    adb shell settings put secure accessibility_enabled 1
    if [ $# -gt 1 ]; then "${@:2}"; fi ) &
  local usuario=$!
  local salida
  salida=$(timeout 240 adb shell am instrument -w -e codigo "$CODIGO" -e codigo_platica "$CODIGO_PLATICA" -e class "booths.android.EmulatorTest#$1" $P.test/androidx.test.runner.AndroidJUnitRunner)
  wait "$usuario"
  echo "$salida"
  grep -q '^OK (1 test)' <<<"$salida" || exit 1
}
probar el_oido_distingue_el_nombre
probar pone_musica_sin_abrir_la_app
probar usa_una_app_de_principio_a_fin
probar con_la_pantalla_apagada_oye_la_orden_y_pone_la_cancion apagar_pantalla 25
probar entra_en_una_platica_y_responde_sin_que_lo_llamen apagar_pantalla 12
CODIGO=$("$PY" -m booths.cli pair | grep -oE '[A-Z0-9]{4}-[A-Z0-9]{4}' | head -n 1) # cada código sirve una vez
probar se_duerme_y_se_despierta_desde_termux parar_y_encender 25
echo "== usar el acceso directo de accesibilidad (burbuja o teclas de volumen)"
preparar() {
  adb shell settings put secure enabled_accessibility_services $P/booths.android.Hands
  adb shell settings put secure accessibility_enabled 1
  adb shell settings put secure accessibility_button_mode 0
  adb shell settings put secure accessibility_shortcut_dialog_shown 1
  adb shell settings put secure "$1" $P/booths.android.Hands
  sleep 5
}
contar() { sleep 5; echo "tras $1, el permiso queda así: [$(adb shell settings get secure enabled_accessibility_services)]"; }
preparar accessibility_button_targets
adb shell cmd accessibility call-system-action 11 # GLOBAL_ACTION_ACCESSIBILITY_BUTTON
contar "el botón"
preparar accessibility_shortcut_target_service
adb shell input keycombination -t 4000 KEYCODE_VOLUME_UP KEYCODE_VOLUME_DOWN
contar "las teclas de volumen"
echo "Emulador: todo correcto"
