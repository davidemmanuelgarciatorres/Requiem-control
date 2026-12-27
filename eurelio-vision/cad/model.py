"""Geometría paramétrica de EURELIO VISION V1 (build123d). Unidades: mm.

Ejes: X a la derecha de quien las usa, Y hacia el frente, Z hacia arriba. Y=0 es la cara frontal del armazón.
Cada pieza es una lista de sólidos con nombre de material; las imprimibles forman un único sólido.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import optics as o
from build123d import (
    Axis,
    Box,
    Circle,
    Compound,
    Cylinder,
    Line,
    Plane,
    Polyline,
    Pos,
    RectangleRounded,
    Rot,
    Sphere,
    Spline,
    extrude,
    fillet,
    make_face,
    sweep,
)

COMBINER_SIZE = (22.0, 20.0, 1.0)
MIRROR_SIZE = (25.0, 17.0, 1.0)
CX, CY, CZ = o.COMBINER
MZ = o.MIRROR[2]
DX = o.DISPLAY_X
POD_X = 71.2  # centro del módulo electrónico


@dataclass
class Piece:
    id: str
    solids: list = field(default_factory=list)  # (material, sólido)
    printable: bool = False

    def add(self, material: str, *shapes) -> "Piece":
        self.solids += [(material, s) for s in shapes]
        return self

    @property
    def shape(self):
        return self.solids[0][1] if len(self.solids) == 1 else Compound(children=[Compound(s.solids()) for _, s in self.solids])


def box(x0, x1, y0, y1, z0, z1):
    return Pos((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2) * Box(x1 - x0, y1 - y0, z1 - z0)


def rounded(shape, radius, axis):
    """Redondea las aristas paralelas a un eje; si la geometría no lo admite se falla, no se oculta."""
    return fillet(shape.edges().filter_by(axis), radius)


def cyl(x, y, z, r, length, axis="z"):
    turn = {"z": Rot(0, 0, 0), "x": Rot(0, 90, 0), "y": Rot(-90, 0, 0)}[axis]
    return Pos(x, y, z) * turn * Cylinder(r, length)


def prism_xz(points, y0, y1):
    """Extruye un polígono dado en (x, z) entre y0 y y1."""
    face = make_face(Plane.XZ * Polyline(*points, close=True))
    return Pos(0, y1, 0) * extrude(face, y1 - y0, dir=(0, -1, 0))


def prism_yz(points, x0, x1):
    face = make_face(Plane.YZ * Polyline(*points, close=True))
    return Pos(x0, 0, 0) * extrude(face, x1 - x0, dir=(1, 0, 0))


def tube(points, radius):
    path = Spline(*points) if len(points) > 2 else Line(*points)
    start = Plane(origin=path @ 0, z_dir=path % 0)
    return sweep(start * Circle(radius), path=path)


def screw(x, y, z, length, axis, head=1):
    """Tornillo M2 simplificado: vástago Ø2 y cabeza Ø3.8 × 1.6."""
    d = {"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}[axis]
    off = head * (length / 2 + 0.8)
    return cyl(x, y, z, 1.0, length, axis) + cyl(x + d[0] * off, y + d[1] * off, z + d[2] * off, 1.9, 1.6, axis)


# --- Armazón -------------------------------------------------------------------------------------------------

def frame():
    front = Plane.XZ
    body = None
    for sx in (-1, 1):
        rim = front * Pos(sx * 33.5, -1.5) * RectangleRounded(55, 41, 17)
        hole = front * Pos(sx * 33.5, -1.5) * RectangleRounded(47, 33, 14)
        piece = extrude(rim - hole, 4)
        body = piece if body is None else body + piece
    body += box(-10, 10, -4, 0, 3, 9)  # puente
    for sx in (-1, 1):
        body += box(min(sx * 58, sx * 70.5), max(sx * 58, sx * 70.5), -4, 0, 2, 10)  # charnelas
        body += box(min(sx * 66.5, sx * 70.5), max(sx * 66.5, sx * 70.5), -9, -3.9, 2, 10)
        body -= cyl(sx * 68.5, -6.8, 6, 1.1, 20)
        body -= box(min(sx * 66, sx * 71), max(sx * 66, sx * 71), -9.1, -4.2, 4, 8)
        pad = Pos(sx * 9.6, -6.5, -9) * Rot(0, sx * 14, sx * 24) * Box(2.6, 7, 13)
        body += pad
    # Placa de la ceja: aquí se atornilla el visor, con ranuras de ±4 mm para la distancia interpupilar.
    plate = rounded(box(40, 64, -4, 0, 12, 33), 4, Axis.Y)
    slots = None
    for x in (46, 57):
        s = Pos(x, -2, 28) * Rot(90, 0, 0) * extrude(RectangleRounded(10.2, 2.2, 1.09), 5, both=True)
        slots = s if slots is None else slots + s
    body = body + plate - slots
    body -= extrude(front * Pos(33.5, -1.5) * RectangleRounded(47, 33, 14), 10, both=True)
    body -= cyl(63.5, 0, 6, 1.1, 20, "y")
    return Piece("armazon", printable=True).add("print_dark", body)


def temple(side):
    z = [(-4.4, 4.1), (-4.4, 7.9), (-9.2, 7.9), (-11, 10), (-96, 10), (-143, -14), (-141, -21), (-97, 1.5), (-11, 2), (-9.2, 4.1)]
    x0, x1 = (66.5, 70.5) if side > 0 else (-70.5, -66.5)
    body = prism_yz(z, x0, x1)
    tips = body.edges().filter_by(Axis.X).filter_by(lambda e: e.center().Y < -90)
    body = fillet(tips, 2.5) - cyl(side * 68.5, -6.8, 6, 1.1, 30)
    return Piece("patilla_der" if side > 0 else "patilla_izq", printable=True).add("print_dark", body)


# --- Visor ---------------------------------------------------------------------------------------------------

def housing():
    wall = 1.6
    outer_line = 1.0 + 1.8  # espejo + pared, medido en perpendicular
    k = outer_line * 2**0.5
    dz = MZ - CX  # la cara del espejo cumple z = x + dz
    top, low, x_end = MZ + 9.8, MZ - 9.6, 70.0
    shell = prism_xz([(17.3, 10), (17.3, 17.3 + dz + k), (top - dz - k, top), (x_end, top), (x_end, low), (44, low), (44, 10)], CY - 10.2, CY + 10.2)
    shell = fillet(shell.edges().filter_by(Axis.X), 3)
    turret = cyl(CX, CY, 14.5, o.LENS_D / 2 + 1.7, 9)
    # El cilindro no debe asomar por encima del plano inclinado.
    turret -= prism_xz([(10, 10 + dz + k), (10, 60), (60 - dz - k, 60)], -10, 40)
    outer = shell + turret + box(41, 62, 0.4, CY - 9, 22, 33)
    mk = 1.0 * 2**0.5
    cavity = prism_xz([(CX - 9.5, 15), (CX - 9.5, CX - 9.5 + dz + mk), (top - wall - dz - mk, top - wall), (x_end + 1, top - wall), (x_end + 1, low + wall), (44.5, low + wall), (44.5, 15)], CY - 8.6, CY + 8.6)
    seat_z = o.LENS_Z + (o.T - o.EDGE_T) / 2
    bore = cyl(CX, CY, (9 + seat_z + o.EDGE_T) / 2, o.LENS_D / 2 + 0.15, seat_z + o.EDGE_T - 9)
    throat = cyl(CX, CY, 17, o.LENS_D / 2 - 1, 4)
    throat -= prism_xz([(10, 10 + dz + mk), (10, 60), (60 - dz - mk, 60)], -10, 40)
    body = outer - cavity - bore - throat
    for x in (46, 57):
        body -= cyl(x, 0, 28, 1.55, 10, "y")  # inserto roscado M2 (Ø3.1)
    body -= box(DX + 0.5, DX + 5.5, CY - 1.1, CY + 1.1, top - 3, top + 1)  # ranura de enfoque ±2 mm
    body -= box(63, 69, CY - 5, CY + 3, low - 1, low + wall + 0.1)  # paso de cables al módulo electrónico
    # Brazos del combinador con ranura a 45°
    w = COMBINER_SIZE[0] / 2
    pts = [(CY - 9.2, -6), (CY - 6, -9.2), (CY + 9.9, 6.7), (CY + 9.9, 11), (CY - 1, 11), (CY - 1, 2.2)]
    for sx in (-1, 1):
        a, b = sorted((CX + sx * (w - 0.8), CX + sx * (w + 1.6)))
        body += prism_yz(pts, a, b)
    body -= cyl(CX, CY, 8, o.LENS_D / 2 + 0.15, 6.01)
    slot = Pos(CX, CY, 0) * Rot(45, 0, 0) * Box(COMBINER_SIZE[0] + 0.3, COMBINER_SIZE[1] + 0.6, 1.2)
    return Piece("carcasa_optica", printable=True).add("print_dark", body - slot)


def optics_parts():
    r, t = o.R, o.T
    z0 = o.LENS_Z
    disc = cyl(CX, CY, z0 + t / 2, o.LENS_D / 2, t)
    glass = disc & (Pos(CX, CY, z0 + r) * Sphere(r)) & (Pos(CX, CY, z0 + t - r) * Sphere(r))
    seat = z0 + (t - o.EDGE_T) / 2
    ring = cyl(CX, CY, (10 + seat) / 2, o.LENS_D / 2, seat - 10) - cyl(CX, CY, 11, o.LENS_D / 2 - 1.3, 10)
    mirror = Pos(CX, CY, MZ) * Rot(0, -45, 0) * Pos(0, 0, 0.5) * Box(MIRROR_SIZE[0], MIRROR_SIZE[1], 1)
    comb = Pos(CX, CY, 0) * Rot(45, 0, 0) * Pos(0, 0, -0.5) * Box(*COMBINER_SIZE)
    # El vidrio va centrado en la ranura; la cara reflejante es la superior.
    return [
        Piece("lente").add("glass", glass),
        Piece("aro_lente", printable=True).add("print_accent", ring),
        Piece("espejo").add("mirror", mirror),
        Piece("combinador").add("combiner", comb),
    ]


def display():
    glass = box(DX, DX + 1.2, CY - 5.8, CY + 5.8, MZ - 7.25, MZ + 7.25)
    active = box(DX - 0.05, DX, CY - o.ACTIVE_H / 2, CY + o.ACTIVE_H / 2, MZ - o.ACTIVE_W / 2, MZ + o.ACTIVE_W / 2)
    pcb = box(DX + 1.2, DX + 2.2, CY - 8, CY + 8, MZ - 7.5, MZ + 7.5)
    pins = [box(DX + 2.2, DX + 4.7, CY - 7.2, CY - 6.6, MZ + dz - 0.3, MZ + dz + 0.3) for dz in (-3.81, -1.27, 1.27, 3.81)]
    oled = Piece("oled").add("oled_glass", glass).add("oled_active", active).add("pcb_blue", pcb).add("metal", *pins)
    c = box(DX + 2.2, DX + 6.2, CY - 8.4, CY + 8.4, MZ - 7.8, MZ + 7.9) - box(DX, DX + 8, CY - 7.4, CY + 6, MZ - 5.5, MZ + 4.5)
    c -= cyl(DX + 4, CY, MZ + 7, 0.8, 6)
    carriage = Piece("carro_pantalla", printable=True).add("print_accent", c)
    lid = rounded(box(70, 71.4, CY - 10.2, CY + 10.2, MZ - 9.6, MZ + 9.8), 3, Axis.X)
    lid += box(68.5, 70, CY - 8.4, CY + 8.4, MZ - 7.8, MZ + 8) - box(68, 71, CY - 7.2, CY + 7.2, MZ - 6.6, MZ + 6.8)
    return [oled, carriage, Piece("tapa_visor", printable=True).add("print_dark", lid)]


# --- Módulo electrónico ----------------------------------------------------------------------------------------

PZ0, PZ1 = -9.6, 16.0
PX0, PX1 = POD_X - 11.2, POD_X + 11.2
CAM_Z = 5.0
LED_X = PX1 - 3.4
MIC_X = PX0 + 3.6
SHUTTER_TRAVEL = 9.6


def pod():
    base = rounded(box(PX0, PX1, 0.4, 18.4, PZ0, PZ1), 4, Axis.Y)
    base -= rounded(box(PX0 + 1.6, PX1 - 1.6, 2.4, 19, PZ0 + 1.6, PZ1 - 1.6), 2.4, Axis.Y)
    base -= box(POD_X - 5.4, POD_X + 5.4, 4, 9.4, PZ0 - 1, PZ0 + 2)  # USB-C
    base -= box(63, 69, CY - 5, CY + 3, PZ1 - 2, PZ1 + 1)  # cables a la pantalla
    base -= cyl(79, 0, -4, 1.6, 8, "y")  # cables a los botones
    base -= cyl(63.5, 0, 6, 1.1, 8, "y")
    front = rounded(box(PX0, PX1, 18.4, 20, PZ0, PZ1), 4, Axis.Y)
    lip = rounded(box(PX0 + 1.75, PX1 - 1.75, 16.8, 18.4, PZ0 + 1.75, PZ1 - 1.75), 2.2, Axis.Y)
    lip -= rounded(box(PX0 + 2.9, PX1 - 2.9, 16, 18.4, PZ0 + 2.9, PZ1 - 2.9), 1.2, Axis.Y)
    front += lip
    for sx in (-1, 1):  # rieles verticales: la tapa baja 9.6 mm para destapar la cámara
        rail = box(5.0, 6.0, 20, 21.5, PZ0 + 0.4, CAM_Z + 6) + box(4.3, 6.0, 21.5, 22.1, PZ0 + 0.4, CAM_Z + 6)
        front += Pos(POD_X, 0, 0) * (rail if sx > 0 else rail.mirror(Plane.YZ))
    front -= cyl(POD_X, 19, CAM_Z, 3.6, 8, "y")
    front -= cyl(LED_X, 19, -5.6, 1.6, 8, "y")
    front -= cyl(MIC_X, 19, -5.6, 0.7, 8, "y")
    shutter = rounded(box(-4.85, 4.85, 20.1, 21.4, CAM_Z - 4.9, CAM_Z + 4.9), 0.8, Axis.Y) + box(-3.4, 3.4, 21.3, 22.8, CAM_Z - 4.4, CAM_Z - 3.2)
    return [
        Piece("caja_electronica", printable=True).add("print_dark", base),
        Piece("frente_electronica", printable=True).add("print_dark", front),
        # Se exporta cerrada; el simulador la baja SHUTTER_TRAVEL mm para mostrarla abierta.
        Piece("tapa_camara", printable=True).add("print_accent", Pos(POD_X, 0, 0) * shutter),
    ]


def electronics():
    z0, z1 = -7.3, 13.7
    xiao = Piece("xiao")
    pcb = rounded(box(POD_X - 8.9, POD_X + 8.9, 4.6, 5.8, z0, z1), 1.8, Axis.Y)
    xiao.add("pcb_black", pcb)
    xiao.add("metal", rounded(box(POD_X - 6, POD_X + 6, 5.8, 8, z0 + 7.5, z0 + 19.5), 0.8, Axis.Y))
    usb = rounded(box(POD_X - 4.5, POD_X + 4.5, 5.8, 9, z0 - 1.3, z0 + 6), 1.4, Axis.Z)
    xiao.add("metal", usb - rounded(box(POD_X - 4.1, POD_X + 4.1, 6.2, 8.6, z0 - 1.4, z0 + 4), 1.1, Axis.Z))
    xiao.add("gold", *[cyl(POD_X + s * 7.62, 5.2, z0 + 2.9 + i * 2.54, 0.8, 1.3, "y") for s in (-1, 1) for i in range(7)])
    sense = Piece("placa_sense")
    sense.add("pcb_black", rounded(box(POD_X - 8.9, POD_X + 8.9, 10.2, 11.2, z0, z1), 1.8, Axis.Y))
    sense.add("metal", box(POD_X - 6.5, POD_X + 6.5, 8.4, 10.2, z0 + 8.2, z0 + 19))
    sense.add("plastic_black", box(POD_X - 5, POD_X + 5, 11.2, 12.4, z0 + 1.6, z0 + 4.4))
    cam = Piece("camara")
    cam.add("plastic_black", box(POD_X - 4.25, POD_X + 4.25, 11.4, 14.6, CAM_Z - 4.25, CAM_Z + 4.25), cyl(POD_X, 16, CAM_Z, 3.6, 2.8, "y"))
    cam.add("glass_dark", cyl(POD_X, 17.45, CAM_Z, 2.2, 0.2, "y"))
    cam.add("flex", box(POD_X - 3, POD_X + 3, 11.2, 11.5, z0 + 3, CAM_Z - 4))
    mic = Piece("microfono").add("metal", box(MIC_X - 1.6, MIC_X + 1.6, 11.2, 12.2, -6.9, -4.3))
    led = Piece("led").add("led", cyl(LED_X, 18.2, -5.6, 1.5, 3.6, "y") + Pos(LED_X, 20, -5.6) * Sphere(1.5), cyl(LED_X, 15.9, -5.6, 1.9, 1, "y"))
    led.add("metal", *[cyl(LED_X + d, 12.6, -5.6, 0.25, 5.6, "y") for d in (-0.9, 0.9)])
    ant = Piece("antena").add("flex", box(70.5, 70.75, -33, -11, 2.4, 9.4)).add("gold", box(70.75, 70.85, -31, -13, 3.6, 8.2))
    return [xiao, sense, cam, mic, led, ant]


# --- Controles -------------------------------------------------------------------------------------------------

YA, YB, YS = -44.0, -55.0, -69.0
TX = 75.6


def controls():
    base = rounded(box(70.5, 80.7, -80, -36, 0, 8.6), 2.4, Axis.Z)
    base -= rounded(box(71.7, 79.5, -78.8, -37.2, 1.4, 9), 1.4, Axis.Z)
    base -= cyl(75.6, -36, 3.2, 1.6, 5, "y")
    lid = rounded(box(70.5, 80.7, -80, -36, 8.6, 9.8), 2.4, Axis.Z)
    lid -= cyl(TX, YA, 9, 2.1, 4) + cyl(TX, YB, 9, 2.1, 4) + box(TX - 1.2, TX + 1.2, YS - 2.8, YS + 2.8, 8, 11)
    board = box(71.9, 79.3, -78.6, -37.4, 2.2, 3.8)
    out = [
        Piece("base_controles", printable=True).add("print_dark", base),
        Piece("tapa_controles", printable=True).add("print_dark", lid),
        Piece("placa_controles").add("pcb_green", board),
    ]
    for pid, y, mat in (("boton_a", YA, "button_a"), ("boton_b", YB, "button_b")):
        b = Piece(pid).add("plastic_black", box(TX - 3, TX + 3, y - 3, y + 3, 3.8, 7.3)).add(mat, cyl(TX, y, 9.2, 1.75, 3.8))
        out.append(b)
    sw = Piece("interruptor").add("metal", box(TX - 1.85, TX + 1.85, YS - 4.25, YS + 4.25, 3.8, 7.4))
    sw.add("switch", box(TX - 0.75, TX + 0.75, YS + 0.6, YS + 2.4, 7.4, 11))
    return out + [sw]


# --- Cables y energía -----------------------------------------------------------------------------------------

def cables():
    disp = Piece("cable_pantalla")
    for i, mat in enumerate(("wire_black", "wire_red", "wire_yellow", "wire_blue")):
        dz = (-3.81, -1.27, 1.27, 3.81)[i]
        x = 64.0 + i * 1.2
        disp.add(mat, tube([(x, 6.8, 8), (x, 9.5, 13), (x + 0.3, 11, 17.6), (DX + 5.2 + i * 0.35, 9.2, MZ + dz - 1.2), (DX + 4.7, CY - 6.9, MZ + dz)], 0.45))
    ctrl = Piece("cable_controles")
    for i, mat in enumerate(("wire_black", "wire_green", "wire_white", "wire_orange")):
        off = (i % 2) * 0.95 - 0.5, (i // 2) * 0.95 - 0.5
        ctrl.add(mat, tube([(79 + off[0], 4, -4 + off[1]), (78.6 + off[0], -4, -3 + off[1]), (76 + off[0], -18, 1.5 + off[1]), (75.6 + off[0], -34, 3.2 + off[1]), (75.6 + off[0], -40, 4.6 + off[1])], 0.42))
    usb = Piece("cable_usb")
    plug = rounded(box(POD_X - 5.2, POD_X + 5.2, 4.4, 10.4, -20, -10.2), 1.6, Axis.Z)
    usb.add("cable_black", plug, tube([(POD_X, 5, -16.5), (POD_X + 0.6, -4, -13), (72.6, -22, -4), (72.8, -60, -3), (72.8, -96, -3.4), (72.8, -128, -18), (70, -150, -42), (62, -160, -74)], 1.6))
    usb.add("metal", rounded(box(POD_X - 4.1, POD_X + 4.1, 6.2, 8.6, -10.2, -5), 1.1, Axis.Z))
    clip = None
    for y, z in ((-88, -3.0), (-112, -9.6)):
        ring = cyl(72.8, y, z, 2.9, 5, "y") - cyl(72.8, y, z, 1.75, 6, "y")
        arm = box(70.4, 72, y - 2.5, y + 2.5, z, z + 9)
        arm -= cyl(72.8, y, z, 1.75, 6, "y")
        clip = ring + arm if clip is None else clip + ring + arm
    return [disp, ctrl, usb, Piece("clip_usb", printable=True).add("print_accent", clip)]


def screws():
    top = MZ + 9.8
    p = Piece("tornillos")
    p.add("metal",
          *[screw(x, -0.8, 28, 6.4, "y", -1) for x in (46, 57)],
          screw(63.5, -0.9, 6, 6.2, "y", -1),
          *[screw(s * 68.5, -6.8, 6, 8.2, "z", 1) for s in (-1, 1)],
          screw(DX + 4, CY, top - 1.6, 4, "z", 1))
    return p


def assemble() -> list[Piece]:
    return [frame(), temple(-1), temple(1), housing(), *optics_parts(), *display(), *pod(), *electronics(), *controls(), *cables(), screws()]
