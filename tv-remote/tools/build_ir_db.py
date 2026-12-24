#!/usr/bin/env python3
"""Genera app/src/main/assets/ir_db.json a partir de la carpeta TVs/ de Flipper-IRDB.

Uso:  python3 build_ir_db.py /ruta/a/flipper-irdb

Cada archivo .ir es un control remoto real capturado por alguien. Aquí:
  1. se traducen los nombres de botones (cada quien escribe "Vol_up", "VOL+", "Volup"...),
  2. se juntan los controles de una marca que mandan los mismos códigos de encendido y volumen,
  3. se ordenan de más a menos común, para que la prueba atine rápido.
"""
import json
import re
import sys
from collections import Counter, OrderedDict
from pathlib import Path

ALIASES = {
    "POWER": "power pwr power_tcl power_seiki on_off standby tv_power tv_pwr tv_on_off powa power2 power_alt",
    "VOL_UP": "vol_up volup volume_up vol+ vol_+ volume_+ volume_plus voll+ right_vol+",
    "VOL_DOWN": "vol_dn vol_down voldown volume_down vol- vol_- volume_- vol_dwn vold voll- vol_donw vol-n",
    "MUTE": "mute vol_mute muting",
    "CH_UP": "ch_next ch_up ch+ channel_up chan_up pr_up p+ p_+ p_up chn_up prog_up prog_+ pg_+ ch_+ up_ch+",
    "CH_DOWN": "ch_prev ch_down ch- channel_down chan_down ch_dn pr_down p- p_- p_down prog_dwn prog_- pg_- ch_-",
    "UP": "up up_arrow arrow_up arrowup up_tcl nav_up",
    "DOWN": "down down_arrow arrow_down dwn dn down_tcl nav_dn arrowdown",
    "LEFT": "left left_arrow arrow_left left_tcl nav_lft arrowleft",
    "RIGHT": "right right_arrow arrow_right right_tcl nav_rgt arrowright",
    "OK": "ok select ok_enter enter_ok select_tcl set_ok nav_ok center enter ent",
    "BACK": "back return back_return return_back back_tcl nav_back retrn",
    "HOME": "home home_tcl smart_hub smarthub smart_home my_apps",
    "MENU": "menu settings setup menu_setup nav_menu menue options option",
    "INPUT": "source input sources tv_av tv_video imput souce tv_input av input_tv",
    "INFO": "info display",
    "EXIT": "exit nav_exit tv_exit",
    "PLAY": "play play_pause playpause play_pa pause_play",
    "PAUSE": "pause",
    "STOP": "stop",
    "REWIND": "rewind rew rwd fast_ba fast_rewind rw rev reverse",
    "FORWARD": "fast_forward fastforward ff fwd fast_fo forward fast_fwd fw fast-forward ffw fast_fw f_forward",
}
for d in range(10):
    ALIASES[f"N{d}"] = f"{d} num{d} num_{d} numpad_{d}"
# alias -> (tecla, prioridad): si un control trae "ok" y "enter", gana el primero de la lista
LOOKUP = {}
for key, names in ALIASES.items():
    for prio, alias in enumerate(names.split()):
        LOOKUP.setdefault(alias, (key, prio))

PROTOCOLS = {"NEC", "NECext", "NEC42", "Samsung32", "RC5", "RC5X", "RC6", "SIRC", "SIRC15",
             "SIRC20", "Kaseikyo", "RCA", "Pioneer"}
# Carpetas que no son una marca de televisión que alguien vaya a buscar por nombre.
SKIP = {"Hotels", "FPD", "DVB-T"}
RENAME = {"AmazonBasics": "Amazon Basics", "Android": "Android TV (genérico)", "FINLUX": "Finlux",
          "ContinentalEdison": "Continental Edison", "MontgomeryWard": "Montgomery Ward",
          "Syntax-Brillian": "Syntax / Olevia"}


def norm(name):
    return re.sub(r"[^a-z0-9+\-]+", "_", name.strip().lower()).strip("_") or name.strip().lower()


def le(text):
    return int.from_bytes(bytes(int(x, 16) for x in text.split()), "little")


def parse(path):
    keys, block = {}, {}

    def flush():
        hit = LOOKUP.get(norm(block.get("name", "")))
        code = encode(block)
        if hit and code:
            key, prio = hit
            if key not in keys or prio < keys[key][0]:
                keys[key] = (prio, code)

    for line in path.read_text("utf-8", "replace").splitlines():
        if ":" not in line or line.lstrip().startswith("#"):
            continue
        k, v = (x.strip() for x in line.split(":", 1))
        if k.lower() == "name":
            flush()
            block = {}
        block[k.lower()] = v
    flush()
    return {k: c for k, (_, c) in keys.items()}


def encode(b):
    try:
        if b.get("type", "").startswith("parsed"):
            if b["protocol"] not in PROTOCOLS:
                return None
            return f"{b['protocol']}:{le(b['address']):X}:{le(b['command']):X}"
        if b.get("type") == "raw":
            data = [int(x) for x in b["data"].split()]
            if not 6 <= len(data) <= 400 or min(data) <= 0 or sum(data) > 1_500_000:
                return None
            return f"raw:{int(b['frequency'])}:{','.join(map(str, data))}"
    except (KeyError, ValueError):
        pass
    return None


def main():
    root = Path(sys.argv[1]) / "TVs"
    brands = OrderedDict()
    skipped = 0
    for folder in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        if not folder.is_dir() or folder.name in SKIP:
            continue
        remotes = []
        for f in sorted(folder.rglob("*.ir")):
            keys = parse(f)
            if "POWER" in keys and ("VOL_UP" in keys or "MUTE" in keys):
                remotes.append(keys)
            else:
                skipped += 1
        groups = OrderedDict()
        for keys in remotes:
            sig = (keys["POWER"], keys.get("VOL_UP", keys.get("MUTE")))
            groups.setdefault(sig, []).append(keys)
        sets = []
        for members in sorted(groups.values(), key=len, reverse=True):
            merged = {}
            for key in ALIASES:
                votes = Counter(m[key] for m in members if key in m)
                if votes:
                    merged[key] = votes.most_common(1)[0][0]
            sets.append({"c": len(members), "k": merged})
        if sets:
            brands[RENAME.get(folder.name, folder.name)] = sets
    # Las teles con sistema Roku (TCL, Hisense, Philips, Onn...) comparten control: marca propia para hallarlas.
    roku = [dict(s) for sets in brands.values() for s in sets if s["k"]["POWER"].startswith("NECext:C7EA:")]
    brands["Roku TV"] = sorted(roku, key=lambda s: (-s["c"], -len(s["k"])))
    out = Path(__file__).resolve().parent.parent / "app/src/main/assets/ir_db.json"
    out.write_text(json.dumps(brands, ensure_ascii=False, separators=(",", ":")) + "\n", "utf-8")
    total = sum(len(s) for s in brands.values())
    print(f"{len(brands)} marcas, {total} juegos de códigos, {skipped} archivos sin encendido/volumen, "
          f"{out.stat().st_size // 1024} KB")
    for b in ("Samsung", "LG", "Hisense", "TCL", "Sony", "Philips", "Panasonic", "Roku TV", "Sharp", "Vizio"):
        print(b, [(s["c"], len(s["k"]), s["k"]["POWER"][:40]) for s in brands[b]][:8])


if __name__ == "__main__":
    main()
