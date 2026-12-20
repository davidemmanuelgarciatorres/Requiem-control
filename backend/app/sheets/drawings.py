"""Objetos de dibujo de una hoja: imágenes, formas, cuadros de texto, íconos, gráficos (`charts.py`) y segmentaciones
de datos (`slicers.py`).

Cada hoja guarda sus objetos en `workbook_sheets.objects`, de abajo hacia arriba (el último se ve encima de los
demás), como el orden Z de Excel. Un objeto se ancla a una celda: fila `r`, columna `c` y el desplazamiento `x`, `y`
en píxeles dentro de esa celda (al 100 % de zoom), con su ancho `w` y alto `h` en píxeles. Al insertar o eliminar filas
y columnas se mueve con su celda sin cambiar de tamaño («Mover pero no cambiar tamaño con celdas» de Excel); si se
elimina su fila o columna, pasa a la siguiente.

Las formas usan los nombres de las formas predefinidas de Office (`prstGeom`), así viajan tal cual en XLSX.
"""

import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator, model_validator

from app.sheets.charts import ChartFields, normalize
from app.sheets.refs import MAX_COLS, MAX_ROWS

MAX_OBJECTS = 500  # por hoja
MAX_PER_OP = 200
MAX_PX = 20_000
COLOR = r"^#[0-9A-Fa-f]{6}$"
ID = r"^[A-Za-z0-9_-]{1,40}$"

# Formas de Insertar → Formas, con el nombre de la forma predefinida de Office (DrawingML `prstGeom`).
SHAPES = (
    "rect", "roundRect", "ellipse", "triangle", "rtTriangle", "diamond", "parallelogram", "trapezoid", "pentagon",
    "hexagon", "octagon", "star5", "star4", "heart", "rightArrow", "leftArrow", "upArrow", "downArrow",
    "leftRightArrow", "chevron", "homePlate", "mathPlus", "cloud", "wedgeRectCallout", "wedgeEllipseCallout", "can",
    "cube", "smileyFace", "lightningBolt", "line", "arrow",
)  # fmt: skip
LINES = ("line", "arrow")  # líneas: sin relleno ni texto

# Insertar → Íconos: los nombres de la biblioteca de íconos de la hoja (lucide, licencia ISC), en el mismo orden que
# `frontend/src/features/spreadsheet/model/icons.ts` (una prueba revisa que coincidan).
ICONS = (
    "chart-bar", "chart-line", "chart-pie", "trending-up", "trending-down", "dollar-sign", "wallet", "credit-card",
    "piggy-bank", "receipt", "calculator", "percent", "shopping-cart", "package", "truck", "store", "building",
    "factory", "briefcase", "users", "user", "user-check", "handshake", "phone", "mail", "message-circle", "calendar",
    "clock", "alarm-clock", "check-circle", "x-circle", "alert-triangle", "info", "help-circle", "star", "heart",
    "thumbs-up", "thumbs-down", "flag", "target", "award", "trophy", "lightbulb", "rocket", "settings", "wrench",
    "lock", "unlock", "shield", "key", "globe", "map-pin", "home", "file-text", "folder", "clipboard", "database",
    "server", "cloud", "wifi", "laptop", "smartphone", "printer", "camera", "leaf", "sun", "moon", "zap", "arrow-up",
    "arrow-down", "arrow-left", "arrow-right",
)  # fmt: skip


# Estilos de segmentación de Excel: claros y oscuros, uno por color de énfasis del tema.
SLICER_STYLES = tuple(f"SlicerStyle{tone}{n}" for tone in ("Light", "Dark") for n in range(1, 7))


class Font(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sz: int = Field(default=11, ge=6, le=96)
    b: bool = False
    i: bool = False
    u: bool = False
    color: str = Field(default="#000000", pattern=COLOR)
    align: Literal["left", "center", "right"] = "center"
    valign: Literal["top", "middle", "bottom"] = "middle"


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=ID)
    name: str = Field(default="", max_length=100)
    alt: str = Field(default="", max_length=2000)  # texto alternativo (lectores de pantalla, accesibilidad)
    r: int = Field(ge=0, lt=MAX_ROWS)
    c: int = Field(ge=0, lt=MAX_COLS)
    x: float = Field(default=0, ge=0, le=MAX_PX)
    y: float = Field(default=0, ge=0, le=MAX_PX)
    w: float = Field(gt=0, le=MAX_PX)
    h: float = Field(gt=0, le=MAX_PX)
    rot: float = Field(default=0, ge=-360, le=360)
    fh: bool = False  # Girar → Voltear horizontalmente
    fv: bool = False  # Girar → Voltear verticalmente
    hidden: bool = False  # Panel de selección: oculto
    group: str | None = Field(default=None, pattern=ID)  # Agrupar: los del mismo grupo se seleccionan y mueven juntos

    @field_validator("name", "alt")
    @classmethod
    def _printable(cls, v: str) -> str:
        return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", v).strip()


class ImageObj(_Base):
    kind: Literal["image"]
    image: str = Field(pattern=r"^[0-9a-f-]{36}$")  # una imagen del libro (`workbook_images`)
    line: str | None = Field(default=None, pattern=COLOR)  # borde
    lw: float = Field(default=1, ge=0, le=20)


class ShapeObj(_Base):
    kind: Literal["shape", "text"]  # «text» = Cuadro de texto (un rectángulo para escribir)
    shape: Literal[SHAPES] = "rect"  # type: ignore[valid-type]
    fill: str | None = Field(default=None, pattern=COLOR)  # sin relleno
    line: str | None = Field(default=None, pattern=COLOR)  # sin contorno
    lw: float = Field(default=1, ge=0, le=20)  # grosor del contorno en puntos
    text: str = Field(default="", max_length=5000)
    font: Font = Field(default_factory=Font)


class IconObj(_Base):
    kind: Literal["icon"]
    icon: Literal[ICONS]  # type: ignore[valid-type]
    fill: str = Field(default="#1F4E79", pattern=COLOR)
    # El ícono dibujado como PNG (lo genera la hoja al insertarlo o cambiar su color): así viaja en XLSX y ODS.
    image: str | None = Field(default=None, pattern=r"^[0-9a-f-]{36}$")


class ChartObj(_Base, ChartFields):
    """Un gráfico (Insertar → Gráfico; el modelo está en `charts.py`)."""

    kind: Literal["chart"]


class SlicerObj(_Base):
    """Una segmentación de datos (Insertar → Segmentación de datos): los elementos de un campo de una tabla dinámica
    (`pivot`, su identificador) o de una columna de una tabla (`table`, su nombre) como botones; elegirlos filtra.
    Lo elegido no se guarda aquí: es el filtro de ese campo o de esa columna (ver `slicers.py`)."""

    kind: Literal["slicer"]
    pivot: str | None = Field(default=None, pattern=ID)
    table: str | None = Field(default=None, min_length=1, max_length=255)
    field: str = Field(min_length=1, max_length=255)
    caption: str = Field(default="", max_length=255)  # el título («» = el nombre del campo)
    header: bool = True  # mostrar el encabezado (título y botones)
    cols: int = Field(default=1, ge=1, le=20)  # columnas de botones
    sort: Literal["asc", "desc"] = "asc"
    style: Literal[SLICER_STYLES] = "SlicerStyleLight1"  # type: ignore[valid-type]

    @model_validator(mode="after")
    def _one_target(self) -> "SlicerObj":
        if (self.pivot is None) == (self.table is None):
            raise ValueError("una segmentación es de una tabla dinámica o de una tabla")
        return self


Drawing = Annotated[ImageObj | ShapeObj | IconObj | ChartObj | SlicerObj, Field(discriminator="kind")]
_ONE: TypeAdapter[Any] = TypeAdapter(Drawing)


def validate(raw: Any) -> dict[str, Any]:
    """Un objeto completo, validado y con sus valores predeterminados escritos (lo que se guarda)."""
    out: dict[str, Any] = _ONE.validate_python(raw).model_dump()
    if out["kind"] == "shape" and out["shape"] in LINES:
        out["fill"] = None
        out["text"] = ""
    if out["kind"] == "chart":
        out = normalize(out)
    return out


def load(raw: Any) -> list[dict[str, Any]]:
    """Los objetos guardados; los que ya no son válidos (o repiten identificador) se descartan."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw or []:
        try:
            obj = validate(item)
        except ValueError:
            continue
        if obj["id"] in seen:
            continue
        seen.add(obj["id"])
        out.append(obj)
    return out[:MAX_OBJECTS]


def dump(objs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [dict(o) for o in objs]


def inside(raw: Any, rows: int, cols: int) -> list[dict[str, Any]]:
    """Los de una hoja de `rows` × `cols` (al importar): un ancla fuera de la hoja pasa a la última fila o columna."""
    out = []
    for o in load(raw):
        out.append({**o, "r": min(o["r"], rows - 1), "c": min(o["c"], cols - 1)})
    return out


def shift(
    raw: Any, axis: str, at: int, count: int, insert: bool, band: tuple[int, int] | None = None
) -> list[dict[str, Any]]:
    """Insertar o eliminar `count` filas (o columnas) desde `at`. Al desplazar celdas (`band`) los objetos no se
    mueven, como en Excel."""
    objs = load(raw)
    if band is not None:
        return objs
    key = "r" if axis == "row" else "c"
    off = "y" if axis == "row" else "x"
    top = (MAX_ROWS if axis == "row" else MAX_COLS) - 1
    out = []
    for o in objs:
        i = o[key]
        if insert:
            if i >= at:
                o = {**o, key: min(i + count, top)}
        elif at <= i < at + count:
            o = {**o, key: at, off: 0}  # su fila o columna se eliminó: queda al inicio de la que sigue
        elif i >= at + count:
            o = {**o, key: i - count}
        out.append(o)
    return out


def images_of(objs: list[dict[str, Any]]) -> set[str]:
    return {o["image"] for o in objs if o["kind"] in ("image", "icon") and o.get("image")}


def next_name(objs: list[dict[str, Any]], base: str) -> str:
    """«Imagen 3», «Rectángulo 2»…: el siguiente número libre para ese nombre."""
    used = {o["name"] for o in objs}
    n = 1
    while f"{base} {n}" in used:
        n += 1
    return f"{base} {n}"
