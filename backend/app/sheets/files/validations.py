"""Validación de datos en los archivos: XLSX al importar y exportar, y el paso común de cualquier formato a las reglas
de REQUIEM (`app.sheets.validation`).

Al leer, cada formato deja en `SheetData.validations` sus reglas en una forma neutra (ver `Neutral`): tipo, operador,
límites (`{"formula": "=…"}` en la sintaxis de REQUIEM con punto decimal y «,» entre argumentos, `{"number": n}` o, en
una lista escrita, `{"items": [...]}`), mensajes, la celda desde la que están escritas las fórmulas (`base`) y los
rangos. Al guardar el libro, `rules_for` las escribe como en el libro destino (su separador decimal y su orden de día
y mes) y las revisa igual que las del cuadro de diálogo: la que no cumple se informa y no se importa.

XLSX: openpyxl no conserva el orden de `sqref` (las fórmulas de una regla están escritas desde la primera celda de su
primer rango) y descarta la extensión `x14` (donde Excel 2010+ guarda las listas que toman sus elementos de otra
hoja), así que las reglas se leen del XML de cada hoja. Al exportar se escriben con el primer rango que openpyxl pone
primero en `sqref` (ordena por columna y fila) y las fórmulas escritas desde ahí.
"""

import io
import posixpath
import re
import zipfile
from typing import Any
from xml.etree import ElementTree

from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from pydantic import ValidationError

from app.errors import ApiError
from app.sheets import validation, values
from app.sheets.calc.engine import parse_formula
from app.sheets.calc.lexer import is_formula
from app.sheets.files.formulas import convert_decimal, from_excel, to_excel
from app.sheets.files.model import Report, SheetData
from app.sheets.refs import MAX_COLS, MAX_ROWS, Rect, col_index

# Regla leída de un archivo, antes de escribirse como en el libro destino: las claves de `validation.RuleSpec` (con
# `f1` y `f2` como límites neutros: {"formula": …}, {"number": …} o {"items": […]}), más `base` ([fila, columna] desde
# donde están escritas las fórmulas) y `ranges`.
Neutral = dict[str, Any]


TEXT_LIMITS = {"input_title": 32, "input_message": 255, "error_title": 32, "error_message": 225}
_BOUNDED = {"whole", "decimal", "date", "time", "length"}
_TWO = {"between", "not_between"}
_NUMBER = re.compile(r"^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$")
_EXTERNAL = re.compile(r"\[\d+\]")  # [1]Hoja!A1: otro libro
_CELL = re.compile(r"^\$?([A-Za-z]{1,3})\$?(\d{1,7})$")
_COLS = re.compile(r"^\$?([A-Za-z]{1,3}):\$?([A-Za-z]{1,3})$")
_ROWS = re.compile(r"^\$?(\d{1,7}):\$?(\d{1,7})$")
DATE1904_SHIFT = 1462  # días entre el sistema de fechas de 1900 y el de 1904 (libros de Mac antiguos)
EXCEL_FORMULA = 255  # lo más largo que Excel admite en un límite o en el origen de una lista (sin «=»)


class Unsupported(ValueError):
    """Una regla que REQUIEM no puede conservar."""


# --------------------------------------------------------------------------- de la forma neutra a las reglas


def number(value: str) -> dict[str, Any] | None:
    return {"number": float(value)} if _NUMBER.match(value.strip()) else None


def formula(text: str) -> dict[str, Any]:
    """Una fórmula ya en la sintaxis de REQUIEM (con punto decimal); se revisa que REQUIEM la pueda leer."""
    if parse_formula(text, ".") is None:
        raise Unsupported(text)
    return {"formula": text}


def clip(item: Neutral, report: Report, sheet: str) -> Neutral:
    """Los mensajes, recortados a lo que admite Excel (y REQUIEM); se informa si se recortó algo."""
    cut = False
    for key, limit in TEXT_LIMITS.items():
        text = item.get(key)
        if isinstance(text, str):
            text = ILLEGAL_CHARACTERS_RE.sub("", text).strip()
            if len(text) > limit:
                text, cut = text[:limit], True
            item[key] = text or None
    if cut:
        report.warn("validation_messages", sheet)
    return item


def _bound_text(bound: dict[str, Any] | None, kind: str, decimal: str, dmy: bool, as_formula: bool) -> str | None:
    if bound is None:
        return None
    if "formula" in bound:
        return convert_decimal(str(bound["formula"]), ".", decimal)
    if "items" in bound:
        sep = validation.list_separator(decimal)
        items = [str(x).strip() for x in bound["items"] if str(x).strip()]
        if any(sep in x for x in items):
            raise Unsupported("separador dentro de un elemento")
        return f"{sep} ".join(items)
    n = float(bound["number"])
    plain = values.value_to_input({"t": "n", "v": n}, decimal=decimal, dmy=dmy) or "0"
    if as_formula:
        return "=" + plain
    if kind in ("date", "time"):
        from app.sheets.files.xlsx_read import input_for  # aquí y no arriba: xlsx_read usa este módulo

        return input_for({"t": "n", "v": n}, "dd/mm/yyyy", decimal, dmy) or plain
    return plain


def _rule(item: Neutral, decimal: str, dmy: bool) -> validation.Rule | None:
    kind = item.get("kind", "any")
    if kind == "any" and not (item.get("input_title") or item.get("input_message")):
        return None  # sin criterio ni mensaje no hace nada (Excel a veces las guarda así)
    spec: dict[str, Any] = {k: item[k] for k in validation.SPEC_FIELDS if k not in ("f1", "f2") and k in item}
    cleaned = None
    for as_formula in (False, True):  # un límite que no se puede escribir como valor (5,5 en un entero) va como fórmula
        spec["f1"] = _bound_text(item.get("f1"), kind, decimal, dmy, as_formula and kind in _BOUNDED)
        spec["f2"] = _bound_text(item.get("f2"), kind, decimal, dmy, as_formula and kind in _BOUNDED)
        try:
            cleaned = validation.clean(validation.RuleSpec(**spec), decimal, dmy)
            break
        except ApiError as e:
            if as_formula or e.code not in ("validation.invalid_value", "validation.min_max"):
                raise Unsupported(e.code) from e
    assert cleaned is not None
    br, bc = item.get("base") or item["ranges"][0][:2]
    rule = validation.Rule(**cleaned.model_dump(), ranges=[[br, bc, br, bc]])
    return validation.with_ranges(rule, [Rect(*x) for x in item["ranges"]], decimal)


def rules_for(data: SheetData, settings: dict[str, Any], report: Report) -> list[dict[str, Any]]:
    """Las reglas de una hoja leída de un archivo, listas para guardarse en `workbook_sheets.validations`."""
    decimal, dmy = str(settings.get("decimal", ".")), bool(settings.get("dmy", True))
    rules: list[validation.Rule] = []
    for raw in data.validations:
        item = clip(dict(raw), report, data.name)
        try:
            rule = _rule(item, decimal, dmy)
        except (Unsupported, ApiError, ValidationError, KeyError, TypeError, ValueError):
            report.warn("validations", data.name)
            continue
        if rule is None:
            continue
        candidate = validation.add(validation.clear(rules, validation.rects(rule), decimal), rule, decimal)
        try:
            validation.check_limits(candidate)
        except ApiError:
            report.warn("validations", data.name)
            continue
        rules = candidate
    return validation.dump(rules)


def follow_renamed(data: SheetData, rewrite: Any) -> None:
    """Las fórmulas de las reglas siguen a las hojas que se renombraron al importar (`rewrite`: fórmula → fórmula)."""
    for item in data.validations:
        for key in ("f1", "f2"):
            bound = item.get(key)
            if isinstance(bound, dict) and "formula" in bound:
                bound["formula"] = rewrite(bound["formula"])


# --------------------------------------------------------------------------- XLSX: lectura

_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_X14 = "http://schemas.microsoft.com/office/spreadsheetml/2009/9/main"
_XM = "http://schemas.microsoft.com/office/excel/2006/main"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
_KINDS = {
    "none": "any",
    "whole": "whole",
    "decimal": "decimal",
    "list": "list",
    "date": "date",
    "time": "time",
    "textLength": "length",
    "custom": "custom",
}
_OPS = {
    "between": "between",
    "notBetween": "not_between",
    "equal": "eq",
    "notEqual": "ne",
    "greaterThan": "gt",
    "lessThan": "lt",
    "greaterThanOrEqual": "ge",
    "lessThanOrEqual": "le",
}
_OPS_OUT = {v: k for k, v in _OPS.items()}
_KINDS_OUT = {v: k for k, v in _KINDS.items() if k != "none"}


def _flag(value: str | None, default: bool = False) -> bool:
    return default if value is None else value.strip().lower() in ("1", "true")


def parse_sqref(text: str) -> list[list[int]]:
    """`A1:B5 D7 F:F 3:3` → rangos [fila, columna, fila final, columna final], en el mismo orden."""
    out: list[list[int]] = []
    for part in text.split():
        part = part.rpartition("!")[2]
        first, _, second = part.partition(":")
        if (m := _COLS.match(part)) is not None:
            c0, c1 = sorted((col_index(m.group(1).upper()), col_index(m.group(2).upper())))
            box = [0, c0, MAX_ROWS - 1, c1]
        elif (m := _ROWS.match(part)) is not None:
            r0, r1 = sorted((int(m.group(1)) - 1, int(m.group(2)) - 1))
            box = [r0, 0, r1, MAX_COLS - 1]
        else:
            a, b = _CELL.match(first), _CELL.match(second or first)
            if a is None or b is None:
                raise Unsupported(part)
            r0, r1 = sorted((int(a.group(2)) - 1, int(b.group(2)) - 1))
            c0, c1 = sorted((col_index(a.group(1).upper()), col_index(b.group(1).upper())))
            box = [r0, c0, r1, c1]
        if box[0] < 0 or box[2] >= MAX_ROWS or box[1] < 0 or box[3] >= MAX_COLS:
            raise Unsupported(part)
        out.append(box)
    if not out:
        raise Unsupported(text)
    return out


def _xlsx_bound(text: str | None, kind: str, date1904: bool) -> dict[str, Any] | None:
    if text is None or not text.strip():
        return None
    text = text.strip()
    if kind == "list" and text.startswith('"'):
        inner = text[1:-1] if len(text) > 1 and text.endswith('"') else text[1:]
        return {"items": [x.strip() for x in inner.replace('""', '"').split(",") if x.strip()]}
    if kind in _BOUNDED and (n := number(text)) is not None:
        if date1904 and kind == "date":
            n["number"] += DATE1904_SHIFT
        return n
    if _EXTERNAL.search(text):
        raise Unsupported(text)
    return formula(from_excel("=" + text))


def _xlsx_rule(el: ElementTree.Element, f1: str | None, f2: str | None, sqref: str, date1904: bool) -> Neutral:
    kind = _KINDS.get(el.get("type") or "none")
    op = _OPS.get(el.get("operator") or "between")
    if kind is None or op is None:
        raise Unsupported(el.get("type") or "")
    ranges = parse_sqref(sqref)
    item: Neutral = {
        "kind": kind,
        "op": op if kind in _BOUNDED else "between",
        "f1": None,
        "f2": None,
        "allow_blank": _flag(el.get("allowBlank")),
        "dropdown": not _flag(el.get("showDropDown")),  # al revés: «1» oculta la flecha
        "show_input": _flag(el.get("showInputMessage")),
        "input_title": el.get("promptTitle"),
        "input_message": el.get("prompt"),
        "show_error": _flag(el.get("showErrorMessage")),
        "error_style": style if (style := el.get("errorStyle")) in ("warning", "information") else "stop",
        "error_title": el.get("errorTitle"),
        "error_message": el.get("error"),
        "base": ranges[0][:2],
        "ranges": ranges,
    }
    if kind != "any":
        item["f1"] = _xlsx_bound(f1, kind, date1904)
        if kind in _BOUNDED and op in _TWO:
            item["f2"] = _xlsx_bound(f2, kind, date1904)
    return item


def _sheet_parts(zf: zipfile.ZipFile) -> dict[str, str]:
    """Nombre de cada hoja → su parte XML dentro del paquete."""
    root = ElementTree.fromstring(zf.read("_rels/.rels"))  # noqa: S314 - expat ≥ 2.4 (entidades limitadas)
    book = next(
        (
            r.get("Target") or ""
            for r in root.iter(f"{{{_PKG}}}Relationship")
            if (r.get("Type") or "").endswith("/officeDocument")
        ),
        "xl/workbook.xml",
    ).lstrip("/")
    folder = posixpath.dirname(book)
    rels = ElementTree.fromstring(  # noqa: S314
        zf.read(posixpath.join(folder, "_rels", posixpath.basename(book) + ".rels"))
    )
    targets = {r.get("Id"): r.get("Target") or "" for r in rels.iter(f"{{{_PKG}}}Relationship")}
    out: dict[str, str] = {}
    for s in ElementTree.fromstring(zf.read(book)).iter(f"{{{_MAIN}}}sheet"):  # noqa: S314
        target = targets.get(s.get(f"{{{_REL}}}id"))
        if target:
            path = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join(folder, target))
            out[s.get("name") or ""] = path
    return out


def _read_part(stream: Any, name: str, date1904: bool, report: Report) -> list[Neutral]:
    out: list[Neutral] = []
    for _event, el in ElementTree.iterparse(stream, events=("end",)):  # noqa: S314
        tag = el.tag
        if tag == f"{{{_MAIN}}}row":
            el.clear()  # las celdas no hacen falta aquí
        elif tag == f"{{{_MAIN}}}dataValidation":
            try:
                out.append(
                    _xlsx_rule(
                        el,
                        el.findtext(f"{{{_MAIN}}}formula1"),
                        el.findtext(f"{{{_MAIN}}}formula2"),
                        el.get("sqref") or "",
                        date1904,
                    )
                )
            except (Unsupported, ValueError):
                report.warn("validations", name)
            el.clear()
        elif tag == f"{{{_X14}}}dataValidation":  # Excel 2010+: listas y límites que leen otra hoja
            try:
                out.append(
                    _xlsx_rule(
                        el,
                        el.findtext(f"{{{_X14}}}formula1/{{{_XM}}}f"),
                        el.findtext(f"{{{_X14}}}formula2/{{{_XM}}}f"),
                        el.findtext(f"{{{_XM}}}sqref") or "",
                        date1904,
                    )
                )
            except (Unsupported, ValueError):
                report.warn("validations", name)
            el.clear()
    return out


def read_xlsx(content: bytes, sheets: list[SheetData], report: Report, *, date1904: bool = False) -> None:
    """Las reglas de cada hoja del archivo en `SheetData.validations` (las que no se pueden leer se informan)."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            parts = _sheet_parts(zf)
            names = set(zf.namelist())
            for sheet in sheets:
                part = parts.get(sheet.name)
                if part is None or part not in names:
                    continue
                with zf.open(part) as stream:
                    sheet.validations = _read_part(stream, sheet.name, date1904, report)
    except (KeyError, ElementTree.ParseError, zipfile.BadZipFile):
        report.warn("validations")  # el libro se importa igual, sin sus reglas


# --------------------------------------------------------------------------- XLSX: escritura


def _excel_bound(raw: str | None, kind: str, decimal: str, dmy: bool, sheets: dict[str, str]) -> str | None:
    """Un límite como va en el archivo (sin «=»). None si no se puede escribir."""
    if raw is None:
        return None
    if is_formula(raw):
        out = to_excel(raw, decimal, sheets)
        return None if out is None or len(out) > EXCEL_FORMULA else ILLEGAL_CHARACTERS_RE.sub("", out)
    if kind == "list":
        items = validation.split_list(raw, decimal)
        if not items or any("," in x for x in items):
            return None  # Excel separa siempre con comas: un elemento con coma no se puede escribir
        text = ",".join(ILLEGAL_CHARACTERS_RE.sub("", x).replace('"', '""') for x in items)
        return f'"{text}"' if len(text) <= validation.MAX_LIST_TEXT else None
    parsed = values.parse_input(raw, decimal=decimal, dmy=dmy).value
    if not parsed or parsed.get("t") != "n":
        return None
    return values.value_to_input(parsed, decimal=".")


def _a1(box: Rect) -> str:
    first = f"{get_column_letter(box.c0 + 1)}{box.r0 + 1}"
    last = f"{get_column_letter(box.c1 + 1)}{box.r1 + 1}"
    return first if first == last else f"{first}:{last}"


def write_xlsx(ws: Any, sheet: Any, settings: dict[str, Any], sheets: dict[str, str]) -> None:
    """Las reglas de la hoja en `ws` (las que Excel no puede representar se omiten)."""
    decimal, dmy = str(settings.get("decimal", ".")), bool(settings.get("dmy", True))
    for rule in validation.load(getattr(sheet, "validations", None)):
        boxes = sorted(validation.rects(rule), key=lambda x: (x.c0, x.r0, x.c1, x.r1))  # así escribe openpyxl sqref
        ar, ac = validation.anchor(rule)
        dr, dc = boxes[0].r0 - ar, boxes[0].c0 - ac
        kind = rule.kind
        f1 = f2 = None
        if kind != "any":
            f1 = _excel_bound(validation.rebase(rule.f1, dr, dc, decimal), kind, decimal, dmy, sheets)
            if f1 is None:
                continue
            if kind in _BOUNDED and rule.op in _TWO:
                f2 = _excel_bound(validation.rebase(rule.f2, dr, dc, decimal), kind, decimal, dmy, sheets)
                if f2 is None:
                    continue

        def text(v: str | None) -> str | None:
            return ILLEGAL_CHARACTERS_RE.sub("", v) if v else None

        kind_out: Any = _KINDS_OUT.get(kind)
        op_out: Any = _OPS_OUT[rule.op] if kind in _BOUNDED else None
        dv = DataValidation(
            type=kind_out,
            operator=op_out,
            formula1=f1,
            formula2=f2,
            allow_blank=rule.allow_blank,
            showDropDown=kind == "list" and not rule.dropdown,
            showInputMessage=rule.show_input,
            showErrorMessage=rule.show_error,
            errorStyle=rule.error_style,
            errorTitle=text(rule.error_title),
            error=text(rule.error_message),
            promptTitle=text(rule.input_title),
            prompt=text(rule.input_message),
            sqref=" ".join(_a1(x) for x in boxes),
        )
        ws.add_data_validation(dv)
