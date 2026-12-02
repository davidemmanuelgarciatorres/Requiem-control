"""Configuración de página de una hoja (Diseño de página): lo que se usa al imprimir o guardar como PDF.

Como Excel: orientación, tamaño de papel, márgenes en pulgadas, escala o «ajustar a N páginas», área de impresión,
filas y columnas que se repiten en cada página, encabezado y pie (izquierda, centro y derecha, con los códigos de
Excel: &P página, &N total de páginas, &D fecha, &T hora, &A hoja, &F libro, && un «&»), saltos de página manuales,
líneas de cuadrícula, encabezados de filas y columnas y centrado en la página.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.sheets.refs import MAX_COLS, MAX_ROWS

PAPERS: dict[str, tuple[float, float]] = {  # ancho × alto en pulgadas (vertical)
    "letter": (8.5, 11),
    "legal": (8.5, 14),
    "tabloid": (11, 17),
    "a3": (11.69, 16.54),
    "a4": (8.27, 11.69),
    "a5": (5.83, 8.27),
}
EXCEL_PAPER = {"letter": 1, "tabloid": 3, "legal": 5, "a3": 8, "a4": 9, "a5": 11}  # paperSize de OOXML
PAPER_FROM_EXCEL = {v: k for k, v in EXCEL_PAPER.items()}
MAX_BREAKS = 1026  # saltos manuales por hoja, como Excel
Paper = Literal["letter", "legal", "tabloid", "a3", "a4", "a5"]


class Margins(BaseModel):
    """Márgenes en pulgadas («Normal» de Excel por omisión)."""

    model_config = ConfigDict(extra="forbid")
    top: float = Field(0.75, ge=0, le=10)
    bottom: float = Field(0.75, ge=0, le=10)
    left: float = Field(0.7, ge=0, le=10)
    right: float = Field(0.7, ge=0, le=10)
    header: float = Field(0.3, ge=0, le=10)
    footer: float = Field(0.3, ge=0, le=10)


class HeaderFooter(BaseModel):
    model_config = ConfigDict(extra="forbid")
    left: str = Field("", max_length=255, pattern=r"^[^\x00-\x08\x0b\x0c\x0e-\x1f]*$")
    center: str = Field("", max_length=255, pattern=r"^[^\x00-\x08\x0b\x0c\x0e-\x1f]*$")
    right: str = Field("", max_length=255, pattern=r"^[^\x00-\x08\x0b\x0c\x0e-\x1f]*$")


def _span(v: list[int] | None, top: int) -> list[int] | None:
    if v is None:
        return None
    if len(v) != 2 or not 0 <= v[0] <= v[1] < top:
        raise ValueError("rango inválido")
    return [int(v[0]), int(v[1])]


class PageSetup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    orientation: Literal["portrait", "landscape"] = "portrait"
    paper: Paper = "letter"
    margins: Margins = Field(default_factory=Margins)
    scale: int = Field(100, ge=10, le=400)  # por ciento, cuando no se ajusta a páginas
    fit: bool = False  # ajustar a `fit_width` × `fit_height` páginas (0 = las que hagan falta)
    fit_width: int = Field(1, ge=0, le=100)
    fit_height: int = Field(0, ge=0, le=100)
    print_area: list[int] | None = None  # [r0, c0, r1, c1]
    title_rows: list[int] | None = None  # [primera, última] filas que se repiten arriba
    title_cols: list[int] | None = None  # [primera, última] columnas que se repiten a la izquierda
    gridlines: bool = False
    headings: bool = False
    center_h: bool = False
    center_v: bool = False
    header: HeaderFooter = Field(default_factory=HeaderFooter)
    footer: HeaderFooter = Field(default_factory=HeaderFooter)
    row_breaks: list[int] = Field(default_factory=list, max_length=MAX_BREAKS)  # salto antes de esa fila
    col_breaks: list[int] = Field(default_factory=list, max_length=MAX_BREAKS)

    @field_validator("print_area")
    @classmethod
    def _area(cls, v: list[int] | None) -> list[int] | None:
        if v is None:
            return None
        if len(v) != 4 or not (0 <= v[0] <= v[2] < MAX_ROWS and 0 <= v[1] <= v[3] < MAX_COLS):
            raise ValueError("área inválida")
        return [int(x) for x in v]

    @field_validator("title_rows")
    @classmethod
    def _rows(cls, v: list[int] | None) -> list[int] | None:
        return _span(v, MAX_ROWS)

    @field_validator("title_cols")
    @classmethod
    def _cols(cls, v: list[int] | None) -> list[int] | None:
        return _span(v, MAX_COLS)

    @field_validator("row_breaks")
    @classmethod
    def _row_breaks(cls, v: list[int]) -> list[int]:
        return sorted({int(x) for x in v if 0 < int(x) < MAX_ROWS})

    @field_validator("col_breaks")
    @classmethod
    def _col_breaks(cls, v: list[int]) -> list[int]:
        return sorted({int(x) for x in v if 0 < int(x) < MAX_COLS})

    @model_validator(mode="after")
    def _fits_in_page(self) -> "PageSetup":
        width, height = paper_size(self)
        m = self.margins
        if m.left + m.right >= width - 0.5 or m.top + m.bottom >= height - 0.5:
            raise ValueError("los márgenes no dejan espacio en la página")
        return self


def paper_size(setup: PageSetup) -> tuple[float, float]:
    w, h = PAPERS[setup.paper]
    return (h, w) if setup.orientation == "landscape" else (w, h)


def load(raw: dict[str, Any] | None) -> PageSetup:
    """La configuración guardada (vacía = la predeterminada; si algo ya no es válido, también la predeterminada)."""
    try:
        return PageSetup.model_validate(raw or {})
    except ValueError:
        return PageSetup()


def dump(setup: PageSetup) -> dict[str, Any]:
    """Solo lo distinto a la configuración predeterminada (así los libros sin cambios guardan `{}`)."""
    return setup.model_dump(exclude_defaults=True)
