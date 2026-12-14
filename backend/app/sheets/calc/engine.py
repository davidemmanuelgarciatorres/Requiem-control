"""Recálculo dentro de un lote de operaciones, con el índice de dependencias guardado en PostgreSQL.

Al final de cada lote:
1. se actualiza el índice (qué rangos lee cada fórmula) de las celdas que cambiaron;
2. se buscan las fórmulas afectadas: las que leen algo que cambió, las que leen a esas, y así; más las volátiles
   (HOY, AHORA, ALEATORIO, INDIRECTO, DESREF), que Excel recalcula siempre;
3. se calculan en orden de dependencias (las referencias circulares dan #REF!, como en Google Sheets) y se guardan
   solo los valores que cambiaron.
Nunca se carga el libro completo: se leen los rangos que piden las fórmulas.
"""

import bisect
import json
import uuid
from collections import defaultdict, deque
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import text

from app.errors import ApiError
from app.sheets import filtering
from app.sheets.calc import structured as st
from app.sheets.calc import xl
from app.sheets.calc.evaluator import Evaluator
from app.sheets.calc.functions import lookup
from app.sheets.calc.lexer import PARSE_ERROR, is_formula
from app.sheets.calc.parser import Call, Node, ParseError, calls_in, names_in, parse, refs_in, srefs_in
from app.sheets.calc.xl import BLANK, Area, Value
from app.sheets.refs import MAX_COLS, MAX_ROWS

if TYPE_CHECKING:
    from app.models import WorkbookSheet
    from app.sheets.ops import Applier

CALC_VERSION = 2  # sube cuando cambia algo que obliga a recalcular los libros guardados (2: nombres definidos)
MAX_EVALUATIONS = 100_000  # fórmulas por lote
MAX_AREA_CELLS = 1_000_000  # celdas con datos que puede leer un rango
_BLOCK_R, _BLOCK_C = 100, 26
Key = tuple[uuid.UUID, int, int]
Box = tuple[uuid.UUID, int, int, int, int]

_DATE_FORMATS = {
    "TODAY": "dd/mm/yyyy",
    "DATE": "dd/mm/yyyy",
    "EDATE": "dd/mm/yyyy",
    "EOMONTH": "dd/mm/yyyy",
    "WORKDAY": "dd/mm/yyyy",
    "DATEVALUE": "dd/mm/yyyy",
    "NOW": "dd/mm/yyyy hh:mm",
    "TIME": "hh:mm",
    "TIMEVALUE": "hh:mm",
}


def _limit(code: str, message: str, **extra: Any) -> ApiError:
    return ApiError(422, code, message, extra or None)


def parse_formula(raw: str, decimal: str) -> Node | None:
    try:
        return parse(raw, decimal)
    except ParseError:
        return None


def auto_format(raw: str, decimal: str) -> str | None:
    """Como Excel: =HOY() o =FECHA(…) en una celda sin formato se muestran como fecha."""
    node = parse_formula(raw, decimal)
    if isinstance(node, Call) and (fn := lookup(node.name)) is not None:
        return _DATE_FORMATS.get(fn.name)
    return None


class Recalc:
    def __init__(self, ap: "Applier") -> None:
        self.ap = ap
        self.db = ap.db
        self.settings: dict[str, Any] = ap.settings
        self.decimal = str(self.settings.get("decimal", "."))
        self.everything = False  # operación «recalc»: todo el libro
        self.reindex: set[uuid.UUID] = set()  # hojas cuyo índice hay que rehacer (filas/columnas movidas, copia)
        self.force: set[Key] = set()
        self.inputs_changed: set[Key] = set()  # celdas cuyo contenido cambió (no solo el formato)
        self.now = datetime.now(UTC)
        self._parsed: dict[str, Node | None] = {}
        self.by_name: dict[str, WorkbookSheet] = {}
        self.dirty: set[Key] = set()
        self._dirty_cols: dict[uuid.UUID, dict[int, list[int]]] = {}
        self.inputs: dict[Key, str] = {}
        self.memo: dict[Key, Value] = {}
        self.visiting: set[Key] = set()
        self.blocks: dict[tuple[uuid.UUID, int, int], dict[tuple[int, int], tuple[str | None, Any]]] = {}
        self.areas: dict[Box, dict[tuple[int, int], Value]] = {}
        self.evaluations = 0
        self.names_changed: set[str] = set()  # nombres (y tablas) creados, cambiados o borrados en este lote
        self.defs: dict[tuple[str | None, str], Node] = {}
        self.geoms: dict[str, st.TableGeom] = {}  # tablas por nombre en mayúsculas
        self.geom_sheet: dict[str, uuid.UUID] = {}
        self.geoms_by_sheet: dict[uuid.UUID, list[st.TableGeom]] = {}

    # ---- utilidades

    def parse(self, raw: str) -> Node | None:
        if raw not in self._parsed:
            self._parsed[raw] = parse_formula(raw, self.decimal)
        return self._parsed[raw]

    def sheet_named(self, name: str) -> "WorkbookSheet | None":
        return self.by_name.get(name.casefold())

    def prepare(self) -> None:
        """Lo que hace falta para evaluar fuera del recálculo (las fórmulas de la validación de datos): las hojas por
        nombre, los nombres definidos y las tablas. El recálculo ya lo deja listo."""
        if not self.by_name:
            self.by_name = {s.name.casefold(): s for s in self.ap.live()}
            self.load_names()
        self.load_tables()

    def evaluator(self, sheet_id: uuid.UUID, r: int, c: int) -> Evaluator:
        """Evaluador para una fórmula que no está guardada en una celda, como si estuviera en (r, c)."""
        return Evaluator(_Ctx(self, (sheet_id, r, c)), lookup)

    # ---- tablas

    def load_tables(self) -> None:
        """Las tablas de las hojas, como están ahora (para resolver `Tabla1[Monto]`)."""
        self.geoms, self.geom_sheet, self.geoms_by_sheet = {}, {}, {}
        for sheet in self.ap.live():
            for t in sheet.tables or []:
                geom = st.geom(t, sheet.name)
                self.geoms[geom.name.upper()] = geom
                self.geom_sheet[geom.name.upper()] = sheet.id
                self.geoms_by_sheet.setdefault(sheet.id, []).append(geom)

    def table_at(self, sheet_id: uuid.UUID, r: int, c: int) -> st.TableGeom | None:
        return next((t for t in self.geoms_by_sheet.get(sheet_id, []) if t.contains(r, c)), None)

    def table_boxes(
        self, home: "WorkbookSheet", nodes: list[Node], names: set[str], at: tuple[int, int] | None
    ) -> list[Box]:
        """Las celdas que leen las referencias a tablas (y los nombres de tabla escritos solos) de una fórmula."""
        out: list[Box] = []
        for s in (s for n in nodes for s in srefs_in(n)):
            key = s.table.upper() if s.table else None
            geom = self.geoms.get(key) if key else (self.table_at(home.id, *at) if at else None)
            if geom is None:
                continue
            if "this_row" in s.items and at is None:  # sin saber la fila: toda la columna de datos
                s = st.SRef(s.text, s.table, frozenset(), s.col0, s.col1, s.parts)
            try:
                r0, c0, r1, c1 = st.area(geom, s, at[0] if at else -1)
            except xl.XlError:
                continue
            out.append((self.geom_sheet[geom.name.upper()], r0, c0, r1, c1))
        for name in names:
            geom = self.geoms.get(name)
            if geom is not None:
                out.append((self.geom_sheet[name], *st.data_area(geom)))
        return out

    def tables_used(self, home: "WorkbookSheet", node: Node, at: tuple[int, int]) -> set[str]:
        """Las tablas que nombra una fórmula sin decir su nombre (`[@Monto]`): la tabla donde está."""
        if any(s.table is None for s in srefs_in(node)):
            geom = self.table_at(home.id, *at)
            if geom is not None:
                return {geom.name.upper()}
        return set()

    def formulas_in(self, sheet: "WorkbookSheet", r0: int, c0: int, r1: int, c1: int) -> dict[tuple[int, int], str]:
        rows = self.db.execute(
            text(
                "SELECT row, col, input FROM sheet_cells WHERE sheet_id = :s AND row BETWEEN :r0 AND :r1 "
                "AND col BETWEEN :c0 AND :c1 AND input LIKE '=%' LIMIT :lim"
            ),
            {"s": sheet.id, "r0": r0, "r1": r1, "c0": c0, "c1": c1, "lim": MAX_AREA_CELLS + 1},
        ).all()
        return {(x.row, x.col): str(x.input) for x in rows}

    # ---- nombres definidos

    def load_names(self) -> None:
        """Definiciones de los nombres del libro: (hoja de alcance o None, NOMBRE) → fórmula ya leída."""
        self.defs = {}
        for item in self.ap.wb.names or []:
            node = self.parse(str(item.get("formula") or ""))
            if node is not None:
                self.defs[(item.get("scope"), str(item.get("name", "")).upper())] = node

    def name_def(self, home: uuid.UUID, name: str) -> Node | None:
        """Primero el nombre de la hoja de la fórmula; si no hay, el del libro (como Excel)."""
        return self.defs.get((str(home), name)) or self.defs.get((None, name))

    def expand(self, home: uuid.UUID, node: Node) -> tuple[list[Node], set[str]]:
        """Definiciones de los nombres que usa la fórmula, también los que usan esos nombres."""
        defs: list[Node] = []
        seen: set[str] = set()
        stack = list(names_in(node))
        while stack and len(seen) < 64:
            name = stack.pop()
            if name in seen:
                continue
            seen.add(name)
            definition = self.name_def(home, name)
            if definition is not None:
                defs.append(definition)
                stack.extend(names_in(definition))
        return defs, seen

    def name_users(self, names: set[str]) -> list[Key]:
        rows = self.db.execute(
            text(
                "SELECT sheet_id, row, col FROM sheet_formulas WHERE workbook_id = :wb AND names && CAST(:n AS text[])"
            ),
            {"wb": self.ap.wb.id, "n": sorted(names)},
        ).all()
        return [(x.sheet_id, x.row, x.col) for x in rows]

    def boxes(self, home: "WorkbookSheet", node: Node, at: tuple[int, int] | None = None) -> tuple[list[Box], bool]:
        """Rangos que lee una fórmula (también a través de nombres definidos y tablas) y si es volátil. `at` es la
        celda de la fórmula (para «esta fila» y las referencias sin nombre de tabla)."""
        defs, _names = self.expand(home.id, node)
        nodes = [node, *defs]
        bare = {name for n in nodes for name in names_in(n, tables=False)}  # `SUMA(Tabla1)`: sus filas de datos
        out = self.table_boxes(home, nodes, bare, at)
        for ref in (ref for n in nodes for ref in refs_in(n)):
            target = self.sheet_named(ref.sheet) if ref.sheet else home
            if target is None:
                continue  # hoja inexistente: la fórmula da #REF! y no depende de nada
            r0 = 0 if ref.r0 is None else ref.r0
            r1 = MAX_ROWS - 1 if ref.r1 is None else ref.r1
            c0 = 0 if ref.c0 is None else ref.c0
            c1 = MAX_COLS - 1 if ref.c1 is None else ref.c1
            out.append((target.id, r0, c0, r1, c1))
        volatile = any((fn := lookup(name)) is not None and fn.volatile for n in nodes for name in calls_in(n))
        return out, volatile

    # ---- índice de dependencias

    def index_cells(self, entries: list[tuple["WorkbookSheet", int, int, str | None]]) -> None:
        if not entries:
            return
        self.db.execute(
            text(
                "DELETE FROM sheet_formulas WHERE (sheet_id, row, col) IN "
                "(SELECT * FROM unnest(CAST(:s AS uuid[]), CAST(:r AS int[]), CAST(:c AS int[])))"
            ),
            {"s": [e[0].id for e in entries], "r": [e[1] for e in entries], "c": [e[2] for e in entries]},
        )
        formulas: list[tuple[uuid.UUID, int, int, bool, str]] = []
        refs: list[tuple[uuid.UUID, int, int, uuid.UUID, int, int, int, int]] = []
        for sheet, r, c, raw in entries:
            if raw is None or not is_formula(raw):
                continue
            node = self.parse(raw)
            boxes, volatile = self.boxes(sheet, node, (r, c)) if node is not None else ([], False)
            names = (self.expand(sheet.id, node)[1] | self.tables_used(sheet, node, (r, c))) if node else set()
            used = ",".join(sorted(names))
            formulas.append((sheet.id, r, c, volatile, used))
            refs.extend((sheet.id, r, c, *box) for box in boxes)
        if formulas:
            self.db.execute(
                text(
                    "INSERT INTO sheet_formulas (sheet_id, row, col, workbook_id, organization_id, volatile, names) "
                    "SELECT t.s, t.r, t.c, :wb, :org, t.v, coalesce(string_to_array(nullif(t.n, ''), ','), '{}') "
                    "FROM unnest(CAST(:s AS uuid[]), CAST(:r AS int[]), CAST(:c AS int[]), CAST(:v AS boolean[]), "
                    "CAST(:n AS text[])) AS t(s, r, c, v, n)"
                ),
                {
                    "wb": self.ap.wb.id,
                    "org": self.ap.wb.organization_id,
                    "s": [f[0] for f in formulas],
                    "r": [f[1] for f in formulas],
                    "c": [f[2] for f in formulas],
                    "v": [f[3] for f in formulas],
                    "n": [f[4] for f in formulas],
                },
            )
        if refs:
            cols = list(zip(*refs, strict=True))
            self.db.execute(
                text(
                    "INSERT INTO sheet_formula_refs (sheet_id, row, col, workbook_id, organization_id, ref_sheet_id, "
                    "r0, c0, r1, c1) SELECT t.s, t.r, t.c, :wb, :org, t.ts, t.r0, t.c0, t.r1, t.c1 FROM unnest("
                    "CAST(:s AS uuid[]), CAST(:r AS int[]), CAST(:c AS int[]), CAST(:ts AS uuid[]), "
                    "CAST(:r0 AS int[]), CAST(:c0 AS int[]), CAST(:r1 AS int[]), CAST(:c1 AS int[])) "
                    "AS t(s, r, c, ts, r0, c0, r1, c1)"
                ),
                {
                    "wb": self.ap.wb.id,
                    "org": self.ap.wb.organization_id,
                    **dict(zip(("s", "r", "c", "ts", "r0", "c0", "r1", "c1"), (list(x) for x in cols), strict=True)),
                },
            )

    def reindex_sheet(self, sheet: "WorkbookSheet") -> list[Key]:
        self.db.execute(text("DELETE FROM sheet_formulas WHERE sheet_id = :s"), {"s": sheet.id})
        rows = self.db.execute(
            text("SELECT row, col, input FROM sheet_cells WHERE sheet_id = :s AND input LIKE '=%'"), {"s": sheet.id}
        ).all()
        self.index_cells([(sheet, x.row, x.col, x.input) for x in rows])
        return [(sheet.id, x.row, x.col) for x in rows]

    def referencing(self, sheet_id: uuid.UUID, exclude_home: bool = True) -> list[Key]:
        """Fórmulas que leen algo de la hoja (por su nombre); las de la propia hoja se tratan aparte."""
        rows = self.db.execute(
            text(
                "SELECT DISTINCT sheet_id, row, col FROM sheet_formula_refs WHERE workbook_id = :wb "
                "AND ref_sheet_id = :t AND (NOT :ex OR sheet_id <> :t)"
            ),
            {"wb": self.ap.wb.id, "t": sheet_id, "ex": exclude_home},
        ).all()
        return [(x.sheet_id, x.row, x.col) for x in rows]

    def dependents(self, cells: set[Key]) -> set[Key]:
        if not cells:
            return set()
        if len(cells) > 2000:  # muchos cambios: se buscan por rectángulo de cada hoja (puede sobrar, nunca faltar)
            box: dict[uuid.UUID, list[int]] = {}
            for s, r, c in cells:
                b = box.setdefault(s, [r, c, r, c])
                b[0], b[1], b[2], b[3] = min(b[0], r), min(b[1], c), max(b[2], r), max(b[3], c)
            rows = self.db.execute(
                text(
                    "SELECT DISTINCT f.sheet_id, f.row, f.col FROM sheet_formula_refs f JOIN unnest("
                    "CAST(:s AS uuid[]), CAST(:r0 AS int[]), CAST(:c0 AS int[]), CAST(:r1 AS int[]), "
                    "CAST(:c1 AS int[])) AS t(s, r0, c0, r1, c1) ON f.ref_sheet_id = t.s AND f.r0 <= t.r1 "
                    "AND f.r1 >= t.r0 AND f.c0 <= t.c1 AND f.c1 >= t.c0 WHERE f.workbook_id = :wb"
                ),
                {
                    "wb": self.ap.wb.id,
                    "s": list(box),
                    "r0": [b[0] for b in box.values()],
                    "c0": [b[1] for b in box.values()],
                    "r1": [b[2] for b in box.values()],
                    "c1": [b[3] for b in box.values()],
                },
            ).all()
        else:
            items = sorted(cells)
            rows = self.db.execute(
                text(
                    "SELECT DISTINCT f.sheet_id, f.row, f.col FROM sheet_formula_refs f JOIN unnest("
                    "CAST(:s AS uuid[]), CAST(:r AS int[]), CAST(:c AS int[])) AS t(s, r, c) ON f.ref_sheet_id = t.s "
                    "AND t.r BETWEEN f.r0 AND f.r1 AND t.c BETWEEN f.c0 AND f.c1 WHERE f.workbook_id = :wb"
                ),
                {
                    "wb": self.ap.wb.id,
                    "s": [k[0] for k in items],
                    "r": [k[1] for k in items],
                    "c": [k[2] for k in items],
                },
            ).all()
        return {(x.sheet_id, x.row, x.col) for x in rows}

    # ---- recálculo

    def run(self) -> None:
        ap = self.ap
        live = ap.live()
        self.by_name = {s.name.casefold(): s for s in live}
        live_ids = {s.id for s in live}
        self.load_names()
        self.load_tables()
        changed = dict(ap.changed)
        inputs = {k: changed[k]["input"] for k in self.inputs_changed if k in changed}
        dirty: set[Key] = set(self.force)
        if self.everything:
            for s in live:
                dirty.update(self.reindex_sheet(s))
        else:
            for sid in self.reindex & live_ids:
                self.reindex_sheet(ap.sheets[sid])
            self.index_cells(
                [
                    (ap.sheets[s], r, c, raw)
                    for (s, r, c), raw in inputs.items()
                    if s not in self.reindex and s in ap.sheets
                ]
            )
        dirty.update(k for k, raw in inputs.items() if is_formula(raw))
        if self.names_changed and not self.everything:
            # Un nombre cambió: las fórmulas que lo usan leen otros rangos (se reindexan) y se recalculan.
            users = [k for k in self.name_users(self.names_changed) if k[0] in live_ids]
            states = self._load(set(users))
            self.index_cells([(ap.sheets[k[0]], k[1], k[2], states[k][0]) for k in users if k in states])
            dirty.update(users)
        manual = self.settings.get("calc") == "manual" and not self.everything
        if not manual and not self.everything:
            volatile = self.db.execute(
                text("SELECT sheet_id, row, col FROM sheet_formulas WHERE workbook_id = :wb AND volatile"),
                {"wb": ap.wb.id},
            ).all()
            dirty.update((x.sheet_id, x.row, x.col) for x in volatile)
            seen = set(inputs) | dirty
            frontier = set(seen)
            while frontier:
                found = self.dependents(frontier) - seen
                if len(seen) + len(found) > MAX_EVALUATIONS:
                    raise _limit(
                        "sheet.recalc_too_large", "El cambio afecta demasiadas fórmulas.", limit=MAX_EVALUATIONS
                    )
                seen |= found
                dirty |= found
                frontier = found
        dirty = {k for k in dirty if k[0] in live_ids}
        if not dirty:
            return
        states = self._load(dirty)
        self.dirty = {k for k in dirty if k in states and is_formula(states[k][0])}
        self.inputs = {k: str(states[k][0]) for k in self.dirty}
        cols: dict[uuid.UUID, dict[int, list[int]]] = defaultdict(lambda: defaultdict(list))
        for sid, r, c in self.dirty:
            cols[sid][c].append(r)
        self._dirty_cols = {sid: {c: sorted(rs) for c, rs in by_col.items()} for sid, by_col in cols.items()}
        for key in self._order():
            self.compute(key)
        updates = []
        for key in sorted(self.dirty):
            raw, old, style = states[key]
            typed = xl.to_typed(self.memo[key])
            if typed != old:
                updates.append((key, typed))
            if typed != old or key in changed:
                ap.changed[key] = {"r": key[1], "c": key[2], "input": raw, "value": typed, "style": style}
        if updates:
            self.db.execute(
                text(
                    "UPDATE sheet_cells AS sc SET value = CAST(t.v AS jsonb) FROM unnest(CAST(:s AS uuid[]), "
                    "CAST(:r AS int[]), CAST(:c AS int[]), CAST(:v AS text[])) AS t(s, r, c, v) "
                    "WHERE sc.sheet_id = t.s AND sc.row = t.r AND sc.col = t.c"
                ),
                {
                    "s": [k[0] for k, _ in updates],
                    "r": [k[1] for k, _ in updates],
                    "c": [k[2] for k, _ in updates],
                    "v": [_dump(v) for _, v in updates],
                },
            )

    def _load(self, keys: set[Key]) -> dict[Key, tuple[str | None, Any, Any]]:
        items = sorted(keys)
        rows = self.db.execute(
            text(
                "SELECT sheet_id, row, col, input, value, style FROM sheet_cells WHERE (sheet_id, row, col) IN "
                "(SELECT * FROM unnest(CAST(:s AS uuid[]), CAST(:r AS int[]), CAST(:c AS int[])))"
            ),
            {"s": [k[0] for k in items], "r": [k[1] for k in items], "c": [k[2] for k in items]},
        ).all()
        return {(x.sheet_id, x.row, x.col): (x.input, x.value, x.style) for x in rows}

    def members(self, sheet_id: uuid.UUID, r0: int, c0: int, r1: int, c1: int) -> list[Key]:
        """Fórmulas por recalcular dentro de un rango."""
        out: list[Key] = []
        for c, rows in self._dirty_cols.get(sheet_id, {}).items():
            if c0 <= c <= c1:
                lo, hi = bisect.bisect_left(rows, r0), bisect.bisect_right(rows, r1)
                out.extend((sheet_id, r, c) for r in rows[lo:hi])
        return out

    def _order(self) -> list[Key]:
        """Orden topológico (Kahn): primero lo que otras fórmulas leen. Lo que queda en un ciclo va al final."""
        indegree = dict.fromkeys(self.dirty, 0)
        after: dict[Key, list[Key]] = defaultdict(list)
        for key in sorted(self.dirty):
            node = self.parse(self.inputs[key])
            if node is None:
                continue
            for box in self.boxes(self.ap.sheets[key[0]], node, (key[1], key[2]))[0]:
                for m in self.members(*box):
                    if m != key:
                        after[m].append(key)
                        indegree[key] += 1
        queue = deque(sorted(k for k, n in indegree.items() if n == 0))
        order: list[Key] = []
        while queue:
            k = queue.popleft()
            order.append(k)
            for nxt in after[k]:
                indegree[nxt] -= 1
                if indegree[nxt] == 0:
                    queue.append(nxt)
        order.extend(sorted(k for k, n in indegree.items() if n > 0))
        return order

    def compute(self, key: Key) -> Value:
        if key in self.memo:
            return self.memo[key]
        if key in self.visiting:
            return xl.REF  # referencia circular
        self.evaluations += 1
        if self.evaluations > MAX_EVALUATIONS:
            raise _limit("sheet.recalc_too_large", "El cambio afecta demasiadas fórmulas.", limit=MAX_EVALUATIONS)
        self.visiting.add(key)
        try:
            node = self.parse(self.inputs[key])
            value: Value = xl.XlError(PARSE_ERROR) if node is None else Evaluator(_Ctx(self, key), lookup).calc(node)
        finally:
            self.visiting.discard(key)
        self.memo[key] = value
        return value

    # ---- lectura de valores (lo recalculado en este lote manda sobre lo guardado)

    def _block(self, sheet_id: uuid.UUID, r: int, c: int) -> dict[tuple[int, int], tuple[str | None, Any]]:
        bk = (sheet_id, r // _BLOCK_R, c // _BLOCK_C)
        block = self.blocks.get(bk)
        if block is None:
            r0, c0 = bk[1] * _BLOCK_R, bk[2] * _BLOCK_C
            rows = self.db.execute(
                text(
                    "SELECT row, col, input, value FROM sheet_cells WHERE sheet_id = :s AND row BETWEEN :r0 AND :r1 "
                    "AND col BETWEEN :c0 AND :c1"
                ),
                {"s": sheet_id, "r0": r0, "r1": r0 + _BLOCK_R - 1, "c0": c0, "c1": c0 + _BLOCK_C - 1},
            ).all()
            block = {(x.row, x.col): (x.input, x.value) for x in rows}
            self.blocks[bk] = block
        return block

    def value(self, sheet_id: uuid.UUID, r: int, c: int) -> Value:
        key = (sheet_id, r, c)
        if key in self.dirty:
            return self.compute(key)
        entry = self._block(sheet_id, r, c).get((r, c))
        return xl.from_typed(entry[1]) if entry else BLANK

    def is_formula_cell(self, sheet_id: uuid.UUID, r: int, c: int) -> bool:
        if (sheet_id, r, c) in self.dirty:
            return True
        entry = self._block(sheet_id, r, c).get((r, c))
        return bool(entry and entry[0] and is_formula(entry[0]))

    def area(self, sheet: "WorkbookSheet", r0: int, c0: int, r1: int, c1: int) -> Area:
        box = (sheet.id, r0, c0, r1, c1)
        base = self.areas.get(box)
        if base is None:
            rows = self.db.execute(
                text(
                    "SELECT row, col, value FROM sheet_cells WHERE sheet_id = :s AND row BETWEEN :r0 AND :r1 "
                    "AND col BETWEEN :c0 AND :c1 AND value IS NOT NULL LIMIT :lim"
                ),
                {"s": sheet.id, "r0": r0, "r1": r1, "c0": c0, "c1": c1, "lim": MAX_AREA_CELLS + 1},
            ).all()
            if len(rows) > MAX_AREA_CELLS:
                raise xl.XlError("#NUM!")
            base = {(x.row, x.col): xl.from_typed(x.value) for x in rows}
            self.areas[box] = base
        cells = dict(base)
        for key in self.members(sheet.id, r0, c0, r1, c1):
            v = self.compute(key)
            if v is BLANK:
                cells.pop((key[1], key[2]), None)
            else:
                cells[(key[1], key[2])] = v
        return Area(sheet.name, r0, c0, r1, c1, cells)


def _dump(v: Any) -> str | None:
    return None if v is None else json.dumps(v, ensure_ascii=False, separators=(",", ":"))


class _Ctx:
    """Contexto del evaluador para una celda del libro."""

    def __init__(self, rc: Recalc, key: Key) -> None:
        sheet = rc.ap.sheets[key[0]]
        self.rc = rc
        self.sheet_id = key[0]
        self.home = sheet.name
        self.home_row = key[1]
        self.home_col = key[2]
        self.settings = rc.settings

    def canonical_sheet(self, name: str) -> str:
        s = self.rc.sheet_named(name)
        return s.name if s else name

    def name(self, name: str) -> Node | None:
        return self.rc.name_def(self.sheet_id, name)

    def table(self, name: str | None) -> st.TableGeom | None:
        if name is None:
            return self.rc.table_at(self.sheet_id, self.home_row, self.home_col)
        return self.rc.geoms.get(name)

    def hidden_rows(self, name: str) -> tuple[list[list[int]], list[list[int]]]:
        s = self.rc.sheet_named(name)
        if s is None:
            return [], []
        return list(s.hidden_rows or []), filtering.filtered_spans(s)  # (los filtros de la hoja y de sus tablas)

    def formulas(self, name: str, r0: int, c0: int, r1: int, c1: int) -> dict[tuple[int, int], str]:
        s = self.rc.sheet_named(name)
        return {} if s is None else self.rc.formulas_in(s, r0, c0, r1, c1)

    def sheet_size(self, name: str) -> tuple[int, int] | None:
        s = self.rc.sheet_named(name)
        return (s.row_count, s.col_count) if s else None

    def cell(self, name: str, r: int, c: int) -> Value:
        s = self.rc.sheet_named(name)
        return BLANK if s is None else self.rc.value(s.id, r, c)

    def area(self, name: str, r0: int, c0: int, r1: int, c1: int) -> Area:
        s = self.rc.sheet_named(name)
        if s is None:
            return Area(name, r0, c0, r1, c1, {})
        return self.rc.area(s, r0, c0, r1, c1)

    def is_formula(self, name: str, r: int, c: int) -> bool:
        s = self.rc.sheet_named(name)
        return s is not None and self.rc.is_formula_cell(s.id, r, c)

    def now(self) -> datetime:
        return self.rc.now
