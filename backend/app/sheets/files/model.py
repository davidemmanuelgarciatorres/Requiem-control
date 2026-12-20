"""Libro leído de un archivo, antes de guardarlo: lo comparten todos los formatos de importación."""

from dataclasses import dataclass, field
from typing import Any

# (entrada, valor, formato): lo mismo que guarda `sheet_cells`. En una fórmula el valor es None hasta recalcular.
Cell = tuple[str | None, dict[str, Any] | None, dict[str, Any] | None]
Key = tuple[int, int]

MAX_LIST = 20  # ejemplos por aviso (hojas, funciones, celdas)


@dataclass
class SheetData:
    name: str
    hidden: bool = False
    color: str | None = None
    cells: dict[Key, Cell] = field(default_factory=dict)
    # Resultado que guardó la aplicación que creó el archivo, por celda con fórmula (para comparar con REQUIEM).
    cached: dict[Key, dict[str, Any] | None] = field(default_factory=dict)
    merges: list[list[int]] = field(default_factory=list)
    col_widths: dict[str, int] = field(default_factory=dict)
    row_heights: dict[str, int] = field(default_factory=dict)
    hidden_rows: list[list[int]] = field(default_factory=list)
    hidden_cols: list[list[int]] = field(default_factory=list)
    frozen_rows: int = 0
    frozen_cols: int = 0
    row_count: int = 1000
    col_count: int = 26
    page_setup: dict[str, Any] = field(default_factory=dict)  # app.sheets.page (solo lo distinto a lo predeterminado)
    # Filtro automático (app.sheets.files.autofilter): rango y criterios; las filas que oculta se reparten al guardar.
    auto_filter: dict[str, Any] = field(default_factory=dict)
    # Filas que el archivo marca como ocultas por un filtro (ODS: `table:visibility="filter"`), aparte de las ocultas a
    # mano; al terminar de leer pasan al filtro de la hoja o, si no tiene, a las ocultas a mano.
    filter_rows: list[list[int]] = field(default_factory=list)
    # Validación de datos (app.sheets.files.validations.Neutral): las reglas tal como vienen del archivo.
    validations: list[dict[str, Any]] = field(default_factory=list)
    # ODS: celdas marcadas con cada regla (`table:content-validation-name`), hasta leer todas las definiciones.
    validation_marks: dict[str, list[list[int]]] = field(default_factory=dict)
    # Formato condicional (app.sheets.files.condformats.Neutral): las reglas tal como vienen del archivo.
    cond_formats: list[dict[str, Any]] = field(default_factory=list)
    # Tablas (app.sheets.tables, sin identificador): las revisa y guarda el servicio (`Applier.adopt_tables`).
    tables: list[dict[str, Any]] = field(default_factory=list)
    # Filtros de esas tablas (XLSX): el rango de la tabla y sus criterios, como los del filtro de la hoja; se guardan
    # con la hoja ya calculada, cuando se sabe qué filas ocultan (`autofilter.place`).
    table_filters: list[dict[str, Any]] = field(default_factory=list)
    # Esquema (Datos → Agrupar): niveles de filas y columnas y grupos contraídos, como `app.sheets.outline.dump`.
    outline: dict[str, Any] = field(default_factory=dict)
    # Ventana Inspección (XLSX `cellWatches`): las celdas que se vigilan, `[[fila, columna], …]`.
    watches: list[list[int]] = field(default_factory=list)
    objects: list[dict[str, Any]] = field(default_factory=list)  # objetos de dibujo (las imágenes ya guardadas)
    # Tablas dinámicas (app.sheets.pivots, sin identificador ni resultado): las calcula el servicio al importar
    # (`Applier.adopt_pivots`) con las celdas del libro ya escritas.
    pivots: list[dict[str, Any]] = field(default_factory=list)
    pivot_charts: dict[str, str] = field(default_factory=dict)  # id del gráfico dinámico → su `pivotSource`
    # Segmentaciones de datos (XLSX): id del objeto provisional que dejó el dibujo → el nombre de la segmentación en el
    # archivo, hasta que `xlsx_slicers` las completa con su caché.
    slicers: dict[str, str] = field(default_factory=dict)


@dataclass
class NameData:
    """Nombre definido leído del archivo. La fórmula ya está en la sintaxis de REQUIEM (=…, separador «,»)."""

    name: str
    formula: str
    sheet: int | None = None  # posición de la hoja si el nombre vale solo en ella
    comment: str | None = None


class Report:
    """Lo que no se pudo conservar, por tipo. La interfaz lo explica en el idioma de cada persona."""

    def __init__(self, fmt: str) -> None:
        self.format = fmt
        self.warnings: dict[str, dict[str, Any]] = {}
        self.details: dict[str, Any] = {}

    def warn(self, code: str, sheet: str | None = None, n: int = 1, item: str | None = None) -> None:
        if n <= 0:
            return
        w = self.warnings.setdefault(code, {"code": code, "count": 0, "sheets": [], "items": []})
        w["count"] += n
        if sheet is not None and sheet not in w["sheets"] and len(w["sheets"]) < MAX_LIST:
            w["sheets"].append(sheet)
        if item is not None and item not in w["items"] and len(w["items"]) < MAX_LIST:
            w["items"].append(item)

    def out(self) -> list[dict[str, Any]]:
        return sorted(self.warnings.values(), key=lambda w: w["code"])


@dataclass
class BookData:
    sheets: list[SheetData]
    report: Report
    # Configuración regional que se dedujo del archivo (p. ej. coma decimal en un CSV separado por «;»).
    settings: dict[str, Any] = field(default_factory=dict)
    names: list[NameData] = field(default_factory=list)
    # Imágenes de los objetos de dibujo (XLSX/ODS): ruta dentro del archivo → bytes. Los objetos de `SheetData.objects`
    # las nombran por esa ruta hasta que el servicio las guarda en el libro y les da su identificador.
    images: dict[str, bytes] = field(default_factory=dict)


def ranges(indexes: list[int]) -> list[list[int]]:
    """[3, 4, 5, 9] → [[3, 5], [9, 9]] (así se guardan las filas y columnas ocultas)."""
    out: list[list[int]] = []
    for i in sorted(set(indexes)):
        if out and out[-1][1] == i - 1:
            out[-1][1] = i
        else:
            out.append([i, i])
    return out
