"""Óptica del visor: trazado de rayos exacto (Snell) a través de una lente biconvexa y dos espejos planos.

Recorrido: OLED → espejo plegador (45°) → lente → combinador semitransparente (45°) → ojo.
Escribe data/optics.json. Son CÁLCULOS con una lente nominal, no mediciones: la focal de la lente que se compre debe
medirse primero (docs/pruebas.md, prueba O1) y FOCAL ajustarse aquí antes de imprimir.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"

# --- Entradas (mm) --------------------------------------------------------------------------------------------
ACTIVE_W, ACTIVE_H = 11.18, 5.58  # área activa del OLED de 0.49"
PX_W, PX_H = 64, 32
FOCAL = 45.0  # nominal de la lente tipo Cardboard
LENS_D = 25.0
N = 1.49  # acrílico (PMMA)
EDGE_T = 1.8  # espesor en el borde: PROVISIONAL
VIRTUAL = 600.0  # distancia buscada de la imagen virtual a la lente
PUPIL = 3.0

# --- Posición de las piezas (X derecha del usuario, Y al frente, Z arriba; Y=0 es la cara frontal del armazón) ---
EYE = (31.5, -17.0, 0.0)  # pupila derecha: media distancia interpupilar media + 17 mm detrás del armazón (PROVISIONAL)
COMBINER = (31.5, 14.6, 0.0)
LENS_Z = 11.5  # vértice inferior de la lente
MIRROR_ABOVE_LENS = 9.5  # del vértice superior al centro del espejo plegador


def lens() -> tuple[float, float, float]:
    """Radio, espesor y desplazamiento del plano principal de una biconvexa simétrica con la focal pedida."""
    r = 2 * FOCAL * (N - 1)
    t = EDGE_T
    for _ in range(60):
        t = EDGE_T + 2 * (r - math.sqrt(r * r - (LENS_D / 2) ** 2))
        r *= (N - 1) * (2 / r - (N - 1) * t / (N * r * r)) * FOCAL
    return r, t, t * FOCAL * (N - 1) / (N * r)


R, T, H = lens()
OBJECT = 1 / (1 / FOCAL + 1 / VIRTUAL)  # pantalla → plano principal
LENS_TO_COMBINER = LENS_Z - COMBINER[2]
COMBINER_TO_EYE = COMBINER[1] - EYE[1]
RELIEF = LENS_TO_COMBINER + COMBINER_TO_EYE
LENS_TOP = LENS_Z + T
MIRROR = (COMBINER[0], COMBINER[1], LENS_TOP + MIRROR_ABOVE_LENS)
# Del plano principal superior al espejo y de ahí, hacia afuera, hasta la pantalla.
DISPLAY_X = MIRROR[0] + OBJECT - (MIRROR[2] - (LENS_TOP - H))


def trace(height: float, angle: float) -> float | None:
    """Rayo desde la pupila hasta el plano de la pantalla con el sistema desdoblado (los espejos planos no cambian la
    longitud). Devuelve la altura en la pantalla o None si el rayo no pasa por la lente."""
    z, y, uz, uy, n1 = -RELIEF, height, math.cos(angle), math.sin(angle), 1.0
    for vertex, radius, n2 in ((0.0, R, N), (T, -R, 1.0)):
        oz = z - (vertex + radius)
        b = oz * uz + y * uy
        disc = b * b - (oz * oz + y * y - R * R)
        if disc < 0:
            return None
        s = -b - math.copysign(math.sqrt(disc), radius)
        z, y = z + s * uz, y + s * uy
        if abs(y) > LENS_D / 2:
            return None
        sign = math.copysign(1, radius)
        nz, ny = (z - vertex - radius) / R * sign, y / R * sign
        mu = n1 / n2
        ci = -(nz * uz + ny * uy)
        k = 1 - mu * mu * (1 - ci * ci)
        if k < 0:
            return None
        g = mu * ci - math.sqrt(k)
        uz, uy, n1 = mu * uz + g * nz, mu * uy + g * ny, n2
    return y + (T - H + OBJECT - z) / uz * uy


def chief_angle(target: float) -> float:
    lo, hi = 0.0, 0.4
    for _ in range(60):
        mid = (lo + hi) / 2
        y = trace(0, -mid)
        lo, hi = (lo, mid) if y is None or abs(y) > target else (mid, hi)
    return lo


def reflect(v, n):
    d = 2 * sum(a * b for a, b in zip(v, n, strict=True))
    return tuple(a - d * b for a, b in zip(v, n, strict=True))


def orientation() -> dict:
    """Sigue los ejes del panel por los dos espejos para saber si el firmware debe voltear la imagen."""
    s = math.sqrt(0.5)
    fold, comb = (-s, 0, s), (0, s, -s)
    right = reflect(reflect((0, 0, 1), fold), comb)  # la derecha del panel queda hacia arriba (+Z)
    up = reflect(reflect((0, 1, 0), fold), comb)  # lo alto del panel queda hacia el frente (+Y)
    return {
        "derecha_del_panel_la_ve": [round(v) for v in right],
        "arriba_del_panel_lo_ve": [round(v) for v in up],
        "horizontal": right[0] < 0,
        "vertical": up[2] < 0,
        "motivo": "Dos reflexiones a 45° no invierten la imagen si el OLED va girado 90° (pines hacia el frente o "
        "atrás según el módulo). Si se monta al revés se corrige en el panel de configuración, sin desarmar.",
    }


def compute() -> dict:
    pitch = ACTIVE_W / PX_W
    sharp = []
    for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
        chief = -chief_angle(frac * ACTIVE_W / 2)

        def hits(per_mm: float, chief: float = chief) -> list[float]:
            hs = [k / 5 * PUPIL / 2 for k in range(-5, 6)]
            ys = [trace(h, math.atan(math.tan(chief) - h * per_mm)) for h in hs]
            return [y for y in ys if y is not None]

        fixed = hits(1 / (VIRTUAL + RELIEF))
        # Al mirar hacia el borde, el ojo reenfoca: se busca la distancia más nítida entre 25 cm y 5 m.
        best = min((hits(0.0002 + i * 0.00005) for i in range(77)), key=lambda v: max(v) - min(v))
        sharp.append({
            "campo": frac,
            "angulo_grados": round(math.degrees(-chief), 2),
            "mancha_px_enfoque_fijo": round((max(fixed) - min(fixed)) / pitch, 2),
            "mancha_px_reenfocando": round((max(best) - min(best)) / pitch, 2),
            "rayos_que_pasan": f"{len(fixed)}/11",
        })
    tan_h, tan_v = ACTIVE_W / 2 / OBJECT, ACTIVE_H / 2 / OBJECT
    fov_h, fov_v = 2 * math.degrees(math.atan(tan_h)), 2 * math.degrees(math.atan(tan_v))
    focus = [{"ajuste_mm": d, "imagen_virtual_mm": round(1 / (1 / (OBJECT + d) - 1 / FOCAL))}
             for d in (-2.0, -1.0, 0.0, 1.0, 2.0)]
    return {
        "aviso": "Valores calculados con una lente nominal. No son mediciones.",
        "focal_mm": FOCAL,
        "diametro_lente_mm": LENS_D,
        "radio_curvatura_mm": round(R, 1),
        "espesor_centro_mm": round(T, 2),
        "pantalla_a_plano_principal_mm": round(OBJECT, 2),
        "pantalla_x_mm": round(DISPLAY_X, 2),
        "espejo_z_mm": round(MIRROR[2], 2),
        "imagen_virtual_al_ojo_mm": round(VIRTUAL + RELIEF),
        "aumento": round(VIRTUAL / OBJECT, 1),
        "campo_visual_h_grados": round(fov_h, 1),
        "campo_visual_v_grados": round(fov_v, 1),
        "pixeles_por_grado": round(PX_W / fov_h, 1),
        "altura_letra_grados": round(fov_v / 32 * 7, 2),
        "relieve_ocular_mm": round(RELIEF, 1),
        "caja_ocular_h_mm": round(LENS_D - 2 * RELIEF * tan_h, 1),
        "caja_ocular_v_mm": round(LENS_D - 2 * RELIEF * tan_v, 1),
        "espejo": orientation(),
        "nitidez": sharp,
        "enfoque": focus,
        "descartado": {
            "lente": "plano-convexa Ø20 f=30 mm",
            "motivo": "El mismo trazado daba más de 8 px de borrosidad al 75 % del campo.",
        },
        "puntos": {"ojo": EYE, "combinador": COMBINER, "lente": [COMBINER[0], COMBINER[1], round(LENS_Z + T / 2, 2)],
                   "espejo": [round(v, 2) for v in MIRROR],
                   "pantalla": [round(DISPLAY_X, 2), MIRROR[1], round(MIRROR[2], 2)]},
    }


if __name__ == "__main__":
    out = compute()
    (DATA / "optics.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(out, ensure_ascii=False, indent=1))
