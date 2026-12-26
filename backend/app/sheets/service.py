"""Libros de REQUIEM Spreadsheet: ciclo de vida, aplicación de operaciones por revisión e historial."""

import uuid
from collections import Counter
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app import audit
from app.errors import ApiError, not_found
from app.models import User, Workbook, WorkbookOp, WorkbookSheet
from app.sheets import accessibility as a11y
from app.sheets import (
    chart_data,
    cleanup,
    column_stats,
    condformat,
    display,
    pivot_charts,
    ranged,
    slicers,
    sorting,
    validation,
)
from app.sheets import drawings as dw
from app.sheets import images as imgs
from app.sheets import pivot_engine as pve
from app.sheets import pivot_source as pvs
from app.sheets import pivots as pv
from app.sheets import views as vw
from app.sheets import watches as wt
from app.sheets.calc import steps, xl
from app.sheets.calc import structured as st
from app.sheets.calc.engine import CALC_VERSION, parse_formula
from app.sheets.calc.lexer import is_formula, ref_text
from app.sheets.calc.parser import Node, RefN, names_in, refs_in, srefs_in
from app.sheets.ops import CONDFORMAT_OPS, FILTER_OPS, TABLE_OPS, VALIDATION_OPS, Applier, OpsIn, batch_kind
from app.sheets.refs import Rect

MAX_WORKBOOKS = 500  # por organización (incluye la papelera)
MAX_READ_CELLS = 50_000  # celdas por lectura de ventana
MAX_MARK_CELLS = 10_000  # celdas por lectura del formato condicional (un bloque de la cuadrícula son 2600)
INLINE_CELLS = 10_000  # celdas cambiadas de una hoja que viajan en la respuesta (si son más, se vuelven a leer)
DEFAULT_SETTINGS = {"locale": "es-MX", "decimal": ".", "dmy": True, "timezone": "America/Mexico_City", "calc": "auto"}


def _now() -> datetime:
    return datetime.now(UTC)


def sheet_out(s: WorkbookSheet) -> dict[str, Any]:
    return {
        "id": str(s.id),
        "name": s.name,
        "position": s.position,
        "color": s.color,
        "hidden": s.hidden,
        **Applier.meta(s),
    }


def live_sheets(db: Session, workbook_id: uuid.UUID) -> list[WorkbookSheet]:
    return list(
        db.execute(
            select(WorkbookSheet)
            .where(WorkbookSheet.workbook_id == workbook_id, WorkbookSheet.deleted_at.is_(None))
            .order_by(WorkbookSheet.position)
        ).scalars()
    )


def workbook_out(db: Session, wb: Workbook) -> dict[str, Any]:
    return {
        "id": str(wb.id),
        "name": wb.name,
        "revision": wb.revision,
        "settings": {**DEFAULT_SETTINGS, **(wb.settings or {})},
        "created_at": wb.created_at.isoformat(),
        "updated_at": wb.updated_at.isoformat(),
        "deleted_at": wb.deleted_at.isoformat() if wb.deleted_at else None,
        "sheets": [sheet_out(s) for s in live_sheets(db, wb.id)],
        "names": list(wb.names or []),
        "views": vw.dump(vw.load(wb.views)),
        # Al abrirlo, quien puede editar pide recalcular: libros de antes del motor de cálculo o con HOY(), AHORA()…
        "needs_recalc": "all" if wb.calc_version < CALC_VERSION else "volatile" if _has_volatile(db, wb.id) else None,
    }


def _has_volatile(db: Session, workbook_id: uuid.UUID) -> bool:
    return bool(
        db.execute(
            text("SELECT EXISTS (SELECT 1 FROM sheet_formulas WHERE workbook_id = :wb AND volatile)"),
            {"wb": workbook_id},
        ).scalar()
    )


def get(
    db: Session, org_id: uuid.UUID, workbook_id: uuid.UUID, *, trashed: bool = False, lock: bool = False
) -> Workbook:
    q = select(Workbook).where(Workbook.id == workbook_id, Workbook.organization_id == org_id)
    if lock:
        q = q.with_for_update()
    wb = db.execute(q).scalar_one_or_none()
    if wb is None or (wb.deleted_at is not None) != trashed:
        raise not_found("workbook")
    return wb


def list_workbooks(db: Session, org_id: uuid.UUID, *, trash: bool = False) -> list[dict[str, Any]]:
    sheets = (
        select(WorkbookSheet.workbook_id, func.count().label("n"))
        .where(WorkbookSheet.deleted_at.is_(None))
        .group_by(WorkbookSheet.workbook_id)
        .subquery()
    )
    q = (
        select(Workbook, sheets.c.n, User.full_name)
        .outerjoin(sheets, sheets.c.workbook_id == Workbook.id)
        .outerjoin(User, User.id == Workbook.updated_by)
        .where(Workbook.organization_id == org_id)
        .where(Workbook.deleted_at.is_not(None) if trash else Workbook.deleted_at.is_(None))
        .order_by(Workbook.updated_at.desc())
        .limit(MAX_WORKBOOKS)
    )
    return [
        {
            "id": str(wb.id),
            "name": wb.name,
            "sheet_count": n or 0,
            "updated_at": wb.updated_at.isoformat(),
            "updated_by": who,
            "deleted_at": wb.deleted_at.isoformat() if wb.deleted_at else None,
        }
        for wb, n, who in db.execute(q).all()
    ]


def _check_quota(db: Session, org_id: uuid.UUID) -> None:
    n = db.execute(select(func.count()).select_from(Workbook).where(Workbook.organization_id == org_id)).scalar_one()
    if n >= MAX_WORKBOOKS:
        raise ApiError(422, "workbook.too_many", "La organización llegó al máximo de libros.", {"limit": MAX_WORKBOOKS})


def clean_name(name: str | None, fallback: str = "Libro sin título") -> str:
    clean = " ".join((name or "").split())[:160]
    return clean or fallback


def create(db: Session, org_id: uuid.UUID, user_id: uuid.UUID, name: str | None) -> Workbook:
    _check_quota(db, org_id)
    wb = Workbook(
        organization_id=org_id,
        name=clean_name(name),
        settings=dict(DEFAULT_SETTINGS),
        revision=0,
        calc_version=CALC_VERSION,
        created_by=user_id,
        updated_by=user_id,
    )
    db.add(wb)
    db.flush()
    db.add(
        WorkbookSheet(
            workbook_id=wb.id,
            organization_id=org_id,
            position=0,
            name="Hoja 1",
            col_widths={},
            row_heights={},
            hidden_rows=[],
            hidden_cols=[],
            merges=[],
        )
    )
    audit.record(
        db, "workbook.create", organization_id=org_id, user_id=user_id, target_type="workbook", target_id=wb.id
    )
    db.flush()
    return wb


def update(db: Session, wb: Workbook, user_id: uuid.UUID, name: str | None, settings: dict[str, Any] | None) -> None:
    if name is not None:
        old = wb.name
        wb.name = clean_name(name, wb.name)
        audit.record(
            db,
            "workbook.rename",
            organization_id=wb.organization_id,
            user_id=user_id,
            target_type="workbook",
            target_id=wb.id,
            details={"from": old, "to": wb.name},
        )
    if settings is not None:
        wb.settings = {**DEFAULT_SETTINGS, **(wb.settings or {}), **settings}
    wb.updated_at, wb.updated_by = _now(), user_id


def duplicate(db: Session, wb: Workbook, user_id: uuid.UUID, name: str | None) -> Workbook:
    _check_quota(db, wb.organization_id)
    copy = Workbook(
        organization_id=wb.organization_id,
        name=clean_name(name, f"Copia de {wb.name}"[:160]),
        settings=dict(wb.settings or {}),
        revision=0,
        created_by=user_id,
        updated_by=user_id,
    )
    db.add(copy)
    db.flush()
    scopes: dict[str, str] = {}
    for s in live_sheets(db, wb.id):
        new = WorkbookSheet(
            workbook_id=copy.id,
            organization_id=wb.organization_id,
            position=s.position,
            name=s.name,
            color=s.color,
            hidden=s.hidden,
            **Applier.meta(s),
        )
        db.add(new)
        db.flush()
        scopes[str(s.id)] = str(new.id)
        db.execute(
            text(
                "INSERT INTO sheet_cells (sheet_id, organization_id, row, col, input, value, style) "
                "SELECT :new, organization_id, row, col, input, value, style FROM sheet_cells WHERE sheet_id = :old"
            ),
            {"new": new.id, "old": s.id},
        )
    imgs.copy_all(db, wb, copy)  # los objetos y las celdas con imagen de la copia usan las mismas imágenes
    # Los nombres definidos de una hoja pasan a la hoja equivalente de la copia.
    copy.names = [
        {**n, "scope": scopes[n["scope"]] if n.get("scope") else None}
        for n in wb.names or []
        if not n.get("scope") or n["scope"] in scopes
    ]
    # Las vistas personalizadas, con las hojas de la copia.
    copy.views = [
        {**v, "sheet": scopes.get(str(v.get("sheet")), v.get("sheet")),
         "sheets": [{**x, "sheet": scopes[x["sheet"]]} for x in v.get("sheets", []) if x.get("sheet") in scopes]}
        for v in wb.views or []
    ]  # fmt: skip
    # Las fórmulas de la copia apuntan a las hojas de la copia (mismos nombres): se indexan y se recalculan.
    applier = Applier(db, copy)
    applier.recalc.everything = True
    applier.recalculate()
    copy.calc_version = CALC_VERSION
    audit.record(
        db,
        "workbook.duplicate",
        organization_id=wb.organization_id,
        user_id=user_id,
        target_type="workbook",
        target_id=copy.id,
        details={"source": str(wb.id)},
    )
    db.flush()
    return copy


def trash(db: Session, wb: Workbook, user_id: uuid.UUID) -> None:
    wb.deleted_at = _now()
    audit.record(
        db,
        "workbook.trash",
        organization_id=wb.organization_id,
        user_id=user_id,
        target_type="workbook",
        target_id=wb.id,
    )


def restore(db: Session, wb: Workbook, user_id: uuid.UUID) -> None:
    wb.deleted_at = None
    wb.updated_at = _now()
    audit.record(
        db,
        "workbook.restore",
        organization_id=wb.organization_id,
        user_id=user_id,
        target_type="workbook",
        target_id=wb.id,
    )


def purge(db: Session, wb: Workbook, user_id: uuid.UUID) -> None:
    audit.record(
        db,
        "workbook.purge",
        organization_id=wb.organization_id,
        user_id=user_id,
        target_type="workbook",
        target_id=wb.id,
        details={"name": wb.name},
    )
    db.delete(wb)


def apply(db: Session, wb: Workbook, user_id: uuid.UUID, body: OpsIn) -> dict[str, Any]:
    """Aplica un lote. `wb` debe estar bloqueado (FOR UPDATE). Devuelve la revisión, la inversa y los cambios."""
    stale = body.base_revision is not None and body.base_revision < wb.revision
    if stale:
        # Edición en paralelo (otra pestaña o persona): los cambios de celdas se combinan (gana el último); los de
        # estructura no, porque moverían las celdas de la otra persona.
        later = db.execute(
            select(WorkbookOp.kind).where(WorkbookOp.workbook_id == wb.id, WorkbookOp.revision > body.base_revision)
        ).scalars()
        if "structure" in set(later) or batch_kind(body.ops) == "structure":
            raise ApiError(
                409, "workbook.conflict", "El libro cambió mientras editabas. Se recargará.", {"revision": wb.revision}
            )
    applier = Applier(db, wb)
    for op in body.ops:
        applier.apply(op)
    applier.sync_tables()
    applier.recalculate()
    applier.enforce_validation()
    applier.check_limits()
    quiet = {"recalc", "replace", "sort", "permute", *FILTER_OPS, *VALIDATION_OPS, *CONDFORMAT_OPS, *TABLE_OPS}
    if all(op.type in quiet for op in body.ops) and not applier.changed and not applier.inverse:
        # Recalcular sin que cambie ningún valor, reemplazar sin coincidencias, ordenar lo que ya estaba en orden o
        # filtrar sin que cambie el filtro no es una edición: no sube la revisión ni queda en el historial.
        db.flush()
        return {
            "revision": wb.revision,
            "op_id": 0,
            "inverse": [],
            "stale": stale,
            "new_sheet": None,
            "refetch": [],
            "cells": [],
            "sheets": [sheet_out(s) for s in applier.live()],
            "names": list(wb.names or []),
            "views": vw.dump(vw.load(wb.views)),
            "info": applier.info,
        }
    return commit(
        db,
        wb,
        user_id,
        applier,
        kind=body.kind if body.kind != "edit" else batch_kind(body.ops),
        ops=[op.model_dump(mode="json", exclude_unset=True) | {"type": op.type} for op in body.ops],
        stale=stale,
    )


def commit(
    db: Session,
    wb: Workbook,
    user_id: uuid.UUID,
    applier: Applier,
    *,
    kind: str,
    ops: list[dict[str, Any]],
    stale: bool,
    skip_cells: frozenset[uuid.UUID] = frozenset(),
) -> dict[str, Any]:
    """Sube la revisión, guarda el lote en el historial (con su inversa) y arma la respuesta. `skip_cells`: hojas que
    el navegador vuelve a leer completas (p. ej. hojas importadas), sin mandar sus celdas en la respuesta."""
    # Una hoja con muchísimas celdas cambiadas (p. ej. ordenar miles de filas) no viaja en la respuesta: el
    # navegador vuelve a leer lo que tiene a la vista.
    per_sheet = Counter(sheet_id for sheet_id, _, _ in applier.changed)
    bulky = {sheet_id for sheet_id, n in per_sheet.items() if n > INLINE_CELLS}
    skip_cells = skip_cells | bulky
    applier.refetch |= bulky
    wb.revision += 1
    wb.updated_at, wb.updated_by = _now(), user_id
    record = WorkbookOp(
        workbook_id=wb.id,
        organization_id=wb.organization_id,
        revision=wb.revision,
        user_id=user_id,
        kind=kind,
        ops=ops,
        inverse=applier.inverse,
    )
    db.add(record)
    db.flush()
    sheets = [sheet_out(s) for s in applier.live()]
    return {
        "revision": wb.revision,
        "op_id": record.id,
        "inverse": applier.inverse,
        "stale": stale,
        "new_sheet": str(applier.new_sheet) if applier.new_sheet else None,
        "refetch": sorted(str(s) for s in applier.refetch) if not stale else [s["id"] for s in sheets],
        "cells": [
            {"sheet": str(sheet_id), "r": r, "c": c, "i": st["input"], "v": st["value"], "s": st["style"]}
            for (sheet_id, r, c), st in applier.changed.items()
            if sheet_id not in skip_cells
        ],
        "sheets": sheets,
        "names": list(wb.names or []),
        "views": vw.dump(vw.load(wb.views)),
        "info": applier.info,
    }


def read_cells(db: Session, wb: Workbook, sheet_id: uuid.UUID, rect: Rect) -> dict[str, Any]:
    sheet = db.execute(
        select(WorkbookSheet).where(
            WorkbookSheet.id == sheet_id, WorkbookSheet.workbook_id == wb.id, WorkbookSheet.deleted_at.is_(None)
        )
    ).scalar_one_or_none()
    if sheet is None:
        raise ApiError(404, "sheet.not_found", "La hoja no existe.")
    if rect.area > MAX_READ_CELLS * 20:  # ventanas razonables; las celdas vacías no cuentan
        raise ApiError(422, "sheet.read_too_large", "Pide un rango más pequeño.")
    rows = db.execute(
        text(
            "SELECT row, col, input, value, style FROM sheet_cells WHERE sheet_id = :s AND row BETWEEN :r0 AND :r1 "
            "AND col BETWEEN :c0 AND :c1 ORDER BY row, col LIMIT :lim"
        ),
        {"s": sheet.id, "r0": rect.r0, "r1": rect.r1, "c0": rect.c0, "c1": rect.c1, "lim": MAX_READ_CELLS + 1},
    ).all()
    used = db.execute(
        text("SELECT max(row), max(col) FROM sheet_cells WHERE sheet_id = :s AND input IS NOT NULL"), {"s": sheet.id}
    ).one()
    return {
        "revision": wb.revision,
        "range": rect.to_list(),
        "truncated": len(rows) > MAX_READ_CELLS,
        "used": [used[0], used[1]] if used[0] is not None else None,
        "cells": [{"r": x.row, "c": x.col, "i": x.input, "v": x.value, "s": x.style} for x in rows[:MAX_READ_CELLS]],
    }


def history(db: Session, wb: Workbook, limit: int = 50) -> list[dict[str, Any]]:
    rows = db.execute(
        select(
            WorkbookOp.id, WorkbookOp.revision, WorkbookOp.kind, WorkbookOp.ops, WorkbookOp.created_at, User.full_name
        )
        .outerjoin(User, User.id == WorkbookOp.user_id)
        .where(WorkbookOp.workbook_id == wb.id)
        .order_by(WorkbookOp.revision.desc())
        .limit(limit)
    ).all()
    out = []
    for op_id, revision, kind, ops, created_at, who in rows:
        counts: dict[str, int] = {}
        for o in ops:
            counts[o["type"]] = counts.get(o["type"], 0) + (len(o.get("cells", [])) or 1)
        out.append(
            {
                "id": op_id,
                "revision": revision,
                "kind": kind,
                "by": who,
                "at": created_at.isoformat(),
                "summary": counts,
            }
        )
    return out


def _live_sheet(db: Session, wb: Workbook, sheet_id: uuid.UUID) -> WorkbookSheet:
    sheet = next((s for s in live_sheets(db, wb.id) if s.id == sheet_id), None)
    if sheet is None:
        raise ApiError(404, "sheet.not_found", "La hoja no existe.")
    return sheet


def validation_rule(db: Session, wb: Workbook, sheet_id: uuid.UUID, r: int, c: int) -> dict[str, Any]:
    """La regla de validación de una celda, con sus fórmulas escritas desde esa celda (como las muestra Excel)."""
    sheet = _live_sheet(db, wb, sheet_id)
    rule = validation.rule_at(validation.load(sheet.validations), r, c)
    if rule is None:
        return {"revision": wb.revision, "rule": None}
    decimal = str({**DEFAULT_SETTINGS, **(wb.settings or {})}["decimal"])
    out = rule.model_dump(mode="json")
    out["f1"] = ranged.at_cell(rule, rule.f1, r, c, decimal)
    out["f2"] = ranged.at_cell(rule, rule.f2, r, c, decimal)
    return {"revision": wb.revision, "rule": out}


def validation_choices(db: Session, wb: Workbook, sheet_id: uuid.UUID, r: int, c: int) -> dict[str, Any]:
    """Lo que muestra la lista desplegable de una celda, tal como se ve en las celdas de origen."""
    sheet = _live_sheet(db, wb, sheet_id)
    rule = validation.rule_at(validation.load(sheet.validations), r, c)
    if rule is None or rule.kind != "list":
        return {"revision": wb.revision, "items": [], "truncated": False}
    items, truncated = validation.Checker(Applier(db, wb).recalc, sheet).choices(rule, r, c)
    return {"revision": wb.revision, "items": [x._asdict() for x in items], "truncated": truncated}


def validation_invalid(db: Session, wb: Workbook, sheet_id: uuid.UUID) -> dict[str, Any]:
    """«Rodear con un círculo datos no válidos»: las celdas con datos que no cumplen la regla de su celda."""
    sheet = _live_sheet(db, wb, sheet_id)
    rules = validation.load(sheet.validations)
    spans = [(i, *x) for i, rule in enumerate(rules) if rule.kind != "any" for x in rule.ranges]
    if not spans:
        return {"revision": wb.revision, "cells": [], "truncated": False}
    rows = db.execute(
        text(
            "SELECT t.i, sc.row, sc.col FROM sheet_cells sc JOIN unnest(CAST(:i AS int[]), CAST(:r0 AS int[]), "
            "CAST(:c0 AS int[]), CAST(:r1 AS int[]), CAST(:c1 AS int[])) AS t(i, r0, c0, r1, c1) "
            "ON sc.row BETWEEN t.r0 AND t.r1 AND sc.col BETWEEN t.c0 AND t.c1 "
            "WHERE sc.sheet_id = :s AND sc.input IS NOT NULL ORDER BY sc.row, sc.col LIMIT :lim"
        ),
        {
            "s": sheet.id,
            "i": [x[0] for x in spans],
            "r0": [x[1] for x in spans],
            "c0": [x[2] for x in spans],
            "r1": [x[3] for x in spans],
            "c1": [x[4] for x in spans],
            "lim": validation.MAX_SCAN + 1,
        },
    ).all()
    recalc = Applier(db, wb).recalc
    checker = validation.Checker(recalc, sheet)
    cells: list[list[int]] = []
    for x in rows[: validation.MAX_SCAN]:
        if not checker.valid(rules[x.i], recalc.value(sheet.id, x.row, x.col), x.row, x.col):
            cells.append([x.row, x.col])
            if len(cells) >= validation.MAX_INVALID:
                break
    truncated = len(rows) > validation.MAX_SCAN or len(cells) >= validation.MAX_INVALID
    return {"revision": wb.revision, "cells": cells, "truncated": truncated}


def cond_format_rules(db: Session, wb: Workbook, sheet_id: uuid.UUID, r: int, c: int) -> dict[str, Any]:
    """Las reglas de formato condicional de la hoja, en orden de prioridad, con sus fórmulas escritas desde la celda
    (r, c), como las muestra el administrador de reglas de Excel con esa celda activa."""
    sheet = _live_sheet(db, wb, sheet_id)
    decimal = str({**DEFAULT_SETTINGS, **(wb.settings or {})}["decimal"])
    rules = condformat.load(sheet.cond_formats)
    return {"revision": wb.revision, "rules": [condformat.view(x, r, c, decimal) for x in rules]}


def cond_format_marks(db: Session, wb: Workbook, sheet_id: uuid.UUID, rect: Rect) -> dict[str, Any]:
    """Cómo se ven las celdas de un bloque con el formato condicional: el formato que se suma al de cada celda, la
    barra de datos y el icono."""
    sheet = _live_sheet(db, wb, sheet_id)
    if rect.area > MAX_MARK_CELLS:
        raise ApiError(422, "sheet.read_too_large", "Pide un rango más pequeño.")
    rect = Rect(rect.r0, rect.c0, min(rect.r1, sheet.row_count - 1), min(rect.c1, sheet.col_count - 1))
    if not sheet.cond_formats or rect.r0 > rect.r1 or rect.c0 > rect.c1:
        return {"revision": wb.revision, "marks": []}
    marker = condformat.Marker(Applier(db, wb).recalc, sheet, wb.revision)
    return {"revision": wb.revision, "marks": marker.marks(rect)}


def trace(db: Session, wb: Workbook, sheet_id: uuid.UUID, r: int, c: int) -> dict[str, Any]:
    sheets = {s.id: s for s in live_sheets(db, wb.id)}
    sheet = sheets.get(sheet_id)
    if sheet is None:
        raise ApiError(404, "sheet.not_found", "La hoja no existe.")
    by_name = {s.name.casefold(): s for s in sheets.values()}
    raw = db.execute(
        text("SELECT input FROM sheet_cells WHERE sheet_id = :s AND row = :r AND col = :c"),
        {"s": sheet_id, "r": r, "c": c},
    ).scalar()
    precedents: list[dict[str, Any]] = []
    decimal = (wb.settings or {}).get("decimal", ".")
    node = parse_formula(raw, decimal) if raw and is_formula(raw) else None
    sources = _with_names(wb, sheet_id, node, decimal) if node is not None else []
    for ref, via in ((ref, via) for n, via in sources for ref in refs_in(n)):
        target = by_name.get(ref.sheet.casefold()) if ref.sheet else sheet
        label = f"{via}: {ref_text(ref)}" if via else ref_text(ref)
        if target is None:
            precedents.append({"sheet": None, "name": ref.sheet, "label": label, "range": None})
            continue
        r0 = 0 if ref.r0 is None else ref.r0
        r1 = target.row_count - 1 if ref.r1 is None else ref.r1
        c0 = 0 if ref.c0 is None else ref.c0
        c1 = target.col_count - 1 if ref.c1 is None else ref.c1
        precedents.append({"sheet": str(target.id), "name": target.name, "label": label, "range": [r0, c0, r1, c1]})
    precedents += _table_precedents(list(sheets.values()), sheet_id, r, c, sources)
    rows = db.execute(
        text(
            "SELECT DISTINCT sheet_id, row, col FROM sheet_formula_refs WHERE workbook_id = :wb AND ref_sheet_id = :s "
            "AND r0 <= :r AND r1 >= :r AND c0 <= :c AND c1 >= :c ORDER BY sheet_id, row, col LIMIT 200"
        ),
        {"wb": wb.id, "s": sheet_id, "r": r, "c": c},
    ).all()
    dependents = [
        {"sheet": str(x.sheet_id), "name": sheets[x.sheet_id].name, "r": x.row, "c": x.col}
        for x in rows
        if x.sheet_id in sheets
    ]
    return {
        "formula": raw if node is not None or (raw and is_formula(raw)) else None,
        "precedents": precedents,
        "dependents": dependents,
    }


def evaluate_steps(db: Session, wb: Workbook, sheet_id: uuid.UUID, r: int, c: int) -> dict[str, Any]:
    """«Evaluar fórmula»: los pasos con los que se calcula la fórmula de la celda (ver calc/steps.py)."""
    sheet = _live_sheet(db, wb, sheet_id)
    if r >= sheet.row_count or c >= sheet.col_count:
        raise ApiError(422, "sheet.invalid_range", "La celda está fuera de la hoja.")
    raw = db.execute(
        text("SELECT input FROM sheet_cells WHERE sheet_id = :s AND row = :r AND col = :c"),
        {"s": sheet_id, "r": r, "c": c},
    ).scalar()
    if not raw or not is_formula(raw):
        raise ApiError(422, "sheet.evaluate_not_formula", "La celda no tiene una fórmula.")
    rc = Applier(db, wb).recalc
    rc.prepare()
    result = steps.evaluate(rc.evaluator(sheet.id, r, c), raw, rc.decimal)

    def sheet_id_of(name: str) -> str | None:
        found = rc.sheet_named(name)
        return str(found.id) if found else None

    return {
        "revision": wb.revision,
        "formula": result.formula,
        "steps": [x.out(sheet_id_of) for x in result.steps],
        "result": result.result.text,
        "kind": result.result.kind,
        "truncated": result.truncated,
        "random": result.random,
        "invalid": result.invalid,
    }


def chart_values(db: Session, wb: Workbook, sheet_id: uuid.UUID) -> dict[str, Any]:
    """Los datos de los gráficos de la hoja (series, categorías y lo calculado), leídos de las celdas ahora."""
    sheet = _live_sheet(db, wb, sheet_id)
    settings = {**DEFAULT_SETTINGS, **(wb.settings or {})}
    return {"revision": wb.revision, **chart_data.sheet_charts(db, live_sheets(db, wb.id), sheet, settings)}


def chart_preview(db: Session, wb: Workbook, sheet_id: uuid.UUID, raw: dict[str, Any]) -> dict[str, Any]:
    """Los datos de un gráfico que todavía no se inserta (la vista previa de «Insertar gráfico»). Solo lee."""
    _live_sheet(db, wb, sheet_id)
    try:
        chart = dw.validate({"id": "preview", "r": 0, "c": 0, "w": 480, "h": 288, **raw, "kind": "chart"})
    except ValueError as e:
        raise ApiError(422, "sheet.chart_invalid", "El gráfico no es válido.", {"detail": str(e)[:500]}) from e
    settings = {**DEFAULT_SETTINGS, **(wb.settings or {})}
    sheets = live_sheets(db, wb.id)
    if chart.get("pivot"):  # un gráfico dinámico: sus series, de la tabla dinámica
        found = pivot_charts.find(sheets, chart["pivot"])
        if found is None:
            raise ApiError(422, "sheet.chart_pivot", "La tabla dinámica del gráfico ya no está en el libro.")
        chart = dw.validate(pivot_charts.bind(chart, found[1], found[0].name))
    return {"revision": wb.revision, **chart_data.preview(db, sheets, chart, settings)}


def slicer_values(db: Session, wb: Workbook, sheet_id: uuid.UUID) -> dict[str, Any]:
    """Los botones de las segmentaciones de datos de la hoja (elementos, elegidos y con datos), leídos ahora."""
    sheet = _live_sheet(db, wb, sheet_id)
    settings = {**DEFAULT_SETTINGS, **(wb.settings or {})}
    return {"revision": wb.revision, **slicers.sheet_slicers(db, live_sheets(db, wb.id), sheet, settings)}


def _pivot_error(e: pv.PivotError) -> ApiError:
    return ApiError(422, e.code, str(e), e.extra or None)


def pivot_source_info(db: Session, wb: Workbook, source: str) -> dict[str, Any]:
    """Los campos de un origen (sus títulos y si son números, fechas o texto) y cuántos registros tiene: lo que
    revisa «Crear tabla dinámica» antes de crearla. Solo lee."""
    try:
        clean = pv.Pivot.model_validate({"id": "x", "name": "x", "source": source, "r": 0, "c": 0}).source
        origin, src = pvs.read(db, live_sheets(db, wb.id), {**DEFAULT_SETTINGS, **(wb.settings or {})}, clean)
    except pv.PivotError as e:
        raise _pivot_error(e) from e
    except ValueError as e:
        raise ApiError(422, "sheet.pivot_source", "El origen debe ser un rango con su hoja o una tabla.") from e
    return {
        "revision": wb.revision,
        "source": clean,
        "sheet": str(origin.sheet.id),
        "range": origin.rect.to_list(),
        "heads": src.heads,
        "kinds": src.kinds,
        "records": len(src.records),
    }


def pivot_items(db: Session, wb: Workbook, sheet_id: uuid.UUID, pivot_id: str, level: str) -> dict[str, Any]:
    """Los elementos de un campo de una tabla dinámica (para su filtro), con los que están ocultos. Solo lee."""
    sheet = _live_sheet(db, wb, sheet_id)
    p = next((x for x in pv.load(sheet.pivots) if x["id"] == pivot_id), None)
    if p is None:
        raise ApiError(404, "sheet.pivot_missing", "La tabla dinámica ya no está en la hoja.")
    settings = {**DEFAULT_SETTINGS, **(wb.settings or {})}
    try:
        _, src = pvs.read(db, live_sheets(db, wb.id), settings, p["source"])
        found = pve.items(src, p, level, settings)
    except pv.PivotError as e:
        raise _pivot_error(e) from e
    return {"revision": wb.revision, "items": found, "truncated": len(found) >= pve.MAX_ITEMS}


def watch_values(db: Session, wb: Workbook) -> dict[str, Any]:
    """Ventana Inspección: cada celda que se vigila en el libro, con su hoja, su contenido, su valor, su formato y el
    nombre definido que apunta solo a ella (si hay), en el orden de las hojas y en el que se agregaron."""
    sheets = live_sheets(db, wb.id)
    decimal = str({**DEFAULT_SETTINGS, **(wb.settings or {})}["decimal"])
    by_name = {s.name.casefold(): s for s in sheets}
    named: dict[tuple[uuid.UUID, int, int], str] = {}
    for item in sorted(wb.names or [], key=lambda x: (x.get("scope") is not None, str(x.get("name", "")).upper())):
        node = parse_formula(str(item.get("formula", "")), decimal)
        if isinstance(node, RefN) and node.ref.kind == "cell" and node.ref.sheet:
            target = by_name.get(node.ref.sheet.casefold())
            if target is not None and node.ref.r0 is not None and node.ref.c0 is not None:
                named.setdefault((target.id, node.ref.r0, node.ref.c0), str(item["name"]))
    out: list[dict[str, Any]] = []
    for s in sheets:
        cells = [(r, c) for r, c in wt.load(s.watches) if r < s.row_count and c < s.col_count]
        if not cells:
            continue
        rows = db.execute(
            text(
                "SELECT row, col, input, value, style FROM sheet_cells WHERE sheet_id = :s "
                "AND (row, col) IN (SELECT * FROM unnest(CAST(:rs AS int[]), CAST(:cs AS int[])))"
            ),
            {"s": s.id, "rs": [r for r, _ in cells], "cs": [c for _, c in cells]},
        ).all()
        found = {(x.row, x.col): x for x in rows}
        for r, c in cells:
            x = found.get((r, c))
            out.append(
                {
                    "sheet": str(s.id),
                    "sheet_name": s.name,
                    "r": r,
                    "c": c,
                    "name": named.get((s.id, r, c)),
                    "i": x.input if x else None,
                    "v": x.value if x else None,
                    "s": x.style if x else None,
                }
            )
    return {"revision": wb.revision, "watches": out}


def _with_names(wb: Workbook, sheet_id: uuid.UUID, node: Node, decimal: str) -> list[tuple[Node, str | None]]:
    """La fórmula y, por cada nombre definido que usa (también los anidados), su definición con el nombre."""
    defs = {(x.get("scope"), str(x.get("name", "")).upper()): x for x in wb.names or []}
    out: list[tuple[Node, str | None]] = [(node, None)]
    seen: set[str] = set()
    stack = sorted(names_in(node), reverse=True)
    while stack and len(seen) < 64:
        name = stack.pop()
        if name in seen:
            continue
        seen.add(name)
        item = defs.get((str(sheet_id), name)) or defs.get((None, name))
        sub = parse_formula(str(item["formula"]), decimal) if item else None
        if item is None or sub is None:
            continue
        out.append((sub, str(item["name"])))
        stack.extend(sorted(names_in(sub) - seen, reverse=True))
    return out


def _table_precedents(
    sheets: list[WorkbookSheet], sheet_id: uuid.UUID, r: int, c: int, sources: list[tuple[Node, str | None]]
) -> list[dict[str, Any]]:
    """Las tablas que lee la fórmula (`Tabla1[Monto]`, `[@Monto]`, `SUMA(Tabla1)`), como celdas. Una tabla o una
    columna que no existe va sin hoja ni nombre (la fórmula da #REF!)."""
    found = {g.name.upper(): (s, g) for s in sheets for g in (st.geom(t, s.name) for t in s.tables or [])}
    here = next((x for x in found.values() if x[0].id == sheet_id and x[1].contains(r, c)), None)
    out: list[dict[str, Any]] = []
    for n, via in sources:
        items: list[tuple[str, Any, st.SRef | None]] = [
            (x.text, found.get(x.table.upper()) if x.table else (None if via else here), x) for x in srefs_in(n)
        ]
        items += [(found[k][1].name, found[k], None) for k in sorted(names_in(n, tables=False)) if k in found]
        for written, target, sref in items:
            label = f"{via}: {written}" if via else written
            rng = None if target is None else _table_area(target[1], sref, r)
            if target is None or rng is None:
                out.append({"sheet": None, "name": None, "label": label, "range": None})
            else:
                out.append({"sheet": str(target[0].id), "name": target[0].name, "label": label, "range": list(rng)})
    return out


def _table_area(geom: st.TableGeom, sref: st.SRef | None, r: int) -> tuple[int, int, int, int] | None:
    try:
        return st.data_area(geom) if sref is None else st.area(geom, sref, r)
    except xl.XlError:
        return None


def accessibility(db: Session, wb: Workbook, limit: int = 50_000) -> dict[str, Any]:
    """Revisar → Comprobar accesibilidad de todo el libro (ver `accessibility.py`)."""
    sheets = live_sheets(db, wb.id)
    cells: a11y.Cells = {}
    if sheets:
        rows = db.execute(
            text(
                "SELECT sheet_id, row, col, input, style FROM sheet_cells WHERE sheet_id = ANY(:ids) "
                "AND style IS NOT NULL "
                "AND (style->'fc' IS NOT NULL OR style->'im' IS NOT NULL OR style->'lk' IS NOT NULL) "
                "ORDER BY sheet_id, row, col LIMIT :lim"
            ),
            {"ids": [s.id for s in sheets], "lim": limit},
        ).all()
        for x in rows:
            cells.setdefault(x.sheet_id, []).append((x.row, x.col, x.input, x.style))
    return a11y.check(sheets, cells)


def cell_errors(db: Session, wb: Workbook, sheet_id: uuid.UUID, limit: int = 500) -> list[dict[str, Any]]:
    if sheet_id not in {s.id for s in live_sheets(db, wb.id)}:
        raise ApiError(404, "sheet.not_found", "La hoja no existe.")
    rows = db.execute(
        text(
            "SELECT row, col, input, value FROM sheet_cells WHERE sheet_id = :s AND value->>'t' = 'e' "
            "ORDER BY row, col LIMIT :lim"
        ),
        {"s": sheet_id, "lim": limit},
    ).all()
    return [{"r": x.row, "c": x.col, "i": x.input, "error": x.value["v"]} for x in rows]


def _area_cells(db: Session, sheet: WorkbookSheet, rect: Rect, limit: int) -> tuple[list[Any], bool]:
    """Las celdas de un rango, por filas, y si había más de `limit` (se leen las primeras)."""
    rows = db.execute(
        text(
            "SELECT row, col, input, value, style FROM sheet_cells WHERE sheet_id = :s "
            "AND row BETWEEN :r0 AND :r1 AND col BETWEEN :c0 AND :c1 ORDER BY row, col LIMIT :lim"
        ),
        {"s": sheet.id, "r0": rect.r0, "r1": rect.r1, "c0": rect.c0, "c1": rect.c1, "lim": limit + 1},
    ).all()
    return list(rows[:limit]), len(rows) > limit


def cleanup_survey(db: Session, wb: Workbook, sheet_id: uuid.UUID, rect: Rect, limit: int = 200_000) -> dict[str, Any]:
    """Limpieza automática: qué se puede arreglar en un rango (sin cambiar nada)."""
    sheet = _live_sheet(db, wb, sheet_id)
    settings = {**DEFAULT_SETTINGS, **(wb.settings or {})}
    cells, truncated = _area_cells(db, sheet, rect, limit)
    counts = cleanup.survey(
        ((x.row, x.col, x.input, display.display(x.value, (x.style or {}).get("nf"), settings)) for x in cells),
        decimal=settings["decimal"],
        dmy=settings["dmy"],
    )
    return {"revision": wb.revision, "cells": len(cells), "truncated": truncated, **counts}


def column_statistics(
    db: Session, wb: Workbook, sheet_id: uuid.UUID, rect: Rect, limit: int = 200_000
) -> dict[str, Any]:
    """Estadísticas de columna: `rect` es de una sola columna; las filas vacías del final no cuentan."""
    sheet = _live_sheet(db, wb, sheet_id)
    settings = {**DEFAULT_SETTINGS, **(wb.settings or {})}
    used = sorting.trim(db, sheet, rect)
    cells, truncated = _area_cells(db, sheet, used, limit) if used else ([], False)
    got = column_stats.stats(used.rows if used else 0, [(x.value, (x.style or {}).get("nf")) for x in cells], settings)
    return {
        "revision": wb.revision,
        "col": rect.c0,
        "range": used.to_list() if used else None,
        "truncated": truncated,
        **got,
    }
