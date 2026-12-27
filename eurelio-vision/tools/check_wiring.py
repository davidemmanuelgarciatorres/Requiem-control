"""Comprobación eléctrica del esquema (reglas tipo ERC). Uso: python tools/check_wiring.py

Revisa compatibilidad de tensiones, pines repetidos o reservados, corriente del LED y presupuesto de energía, y que el
firmware use exactamente los mismos pines. Escribe data/checks.json. No sustituye medir el circuito real.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STRAPPING = {0, 3, 45, 46}  # pines de arranque del ESP32-S3
SD = {7, 8, 9, 21}
FLASH_PSRAM = set(range(26, 38))


def run(wiring: dict, pins_h: str) -> list[dict]:
    comps = {c["id"]: c for c in wiring["componentes"]}
    pins = {f"{c['id']}.{p['id']}": p for c in comps.values() for p in c["pines"]}
    nets = {n["id"]: n for n in wiring["redes"]}
    used = [node for n in nets.values() for node in n["nodos"]]
    out = []

    def check(name: str, ok: bool, detail: str) -> None:
        out.append({"nombre": name, "ok": bool(ok), "detalle": detail})

    unknown = [u for u in used if u not in pins]
    dup = sorted({u for u in used if used.count(u) > 1})
    loose = sorted(set(pins) - set(used))
    check("Cada pin está en una sola red", not (unknown or dup or loose), f"{len(used)} conexiones, {len(loose)} pines sueltos")

    external = [g for u in used if isinstance(g := pins.get(u, {}).get("gpio"), int)]
    internal = {g for u in used if isinstance(pins.get(u, {}).get("gpio"), list) for g in pins[u]["gpio"]}
    check("Ningún GPIO se repite", len(external) == len(set(external)) and not internal & set(external), f"GPIO externos: {', '.join(map(str, sorted(external)))}")
    bad = set(external) & (STRAPPING | SD | FLASH_PSRAM | {43})
    check("Sin pines de arranque, memoria ni microSD", not bad, "GPIO0, 3, 43, 45, 46 y los de memoria quedan libres" if not bad else f"en conflicto: {sorted(bad)}")

    volt_ok, detail = True, []
    for n in nets.values():
        src = [pins[u]["v"] for u in n["nodos"] if pins[u]["tipo"] == "fuente"]
        volt_ok &= len(src) <= 1
        for u in n["nodos"]:
            p = pins[u]
            if p["tipo"] == "consumo":
                volt_ok &= bool(src) and p["v_min"] <= src[0] <= p["v_max"]
                detail.append(f"{u} recibe {src[0] if src else 0} V (admite {p['v_min']} a {p['v_max']} V)")
    check("Tensión de cada alimentación dentro de rango", volt_ok, "; ".join(detail))
    logic = [u for n in nets.values() if any(pins[u].get("gpio") for u in n["nodos"]) for u in n["nodos"] if pins[u].get("v_max", 3.3) < 3.3 or pins[u].get("v", 3.3) > 3.6]
    check("Ninguna señal de 5 V llega a un GPIO", not logic, "Todas las señales externas trabajan a 3.3 V")

    ma = (3.3 - comps["led"]["vf"]) / comps["r1"]["ohm"] * 1000
    check("Corriente del LED segura", 1 <= ma <= 10, f"{ma:.1f} mA")
    grounds = {u for u, p in pins.items() if p["tipo"] == "tierra"}
    check("Todas las tierras unidas", grounds == set(nets["GND"]["nodos"]), f"{len(grounds)} puntos")
    battery = re.search(r"bater|lipo|vbat", json.dumps([c["pines"] for c in comps.values()]), re.I)
    check("Sin batería en el circuito", not battery, "La única energía entra por USB-C")

    board, oled, led = 347, 15 * 3.3 / 5 / 0.85, ma * 3.3 / 5 / 0.85
    total = board + oled + led
    check("Pico estimado menor que 500 mA de un puerto USB 2.0", total < 500, f"{board} (placa, dato de Seeed) + {oled:.0f} (OLED, estimado) + {led:.0f} (LED) = {total:.0f} mA a 5 V")

    fw = dict(re.findall(r"constexpr int (PIN_\w+) = (\d+);", pins_h))
    same = {n["constante"]: next(pins[u]["gpio"] for u in n["nodos"] if u.startswith("mcu.")) for n in nets.values() if n.get("constante")}
    check("El firmware usa estos mismos pines", all(int(fw.get(k, -1)) == v for k, v in same.items()), ", ".join(f"{k}={v}" for k, v in same.items()))
    return out


if __name__ == "__main__":
    header = ROOT / "firmware" / "src" / "pins.h"
    result = run(json.loads((ROOT / "data" / "wiring.json").read_text()), header.read_text() if header.exists() else "")
    (ROOT / "data" / "checks.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    for r in result:
        print("OK   " if r["ok"] else "FALLA", r["nombre"], "·", r["detalle"])
    sys.exit(0 if all(r["ok"] for r in result) else 1)
