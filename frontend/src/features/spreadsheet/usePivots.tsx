import { useMemo, useState, type ReactNode } from 'react';
import { interpolate } from '../../lib/format';
import { sheetsApi } from './api';
import { PromptDialog } from './Chrome';
import type { PivotCommand } from './commands';
import { ConfirmDialog } from './Dialogs';
import type { GridPivotMark, GridPivots, Pos } from './Grid';
import { a1 } from './model/a1';
import { selectionRef } from './model/names';
import {
  fieldOfLevel, headLevels, isFiltered, levelsOf, marksOf, newPivot, nextPivotName, optionsOf, pivotAt, pivotRect, pivotsOf, putOp, setOptions, setValue,
  toggleItem, VALUES, type Pivot, type PlacedMark,
} from './model/pivots';
import type { Table } from './model/tables';
import type { Op, OpsResult, Rect, SheetMeta, Workbook } from './model/types';
import { FieldSettingsDialog, PivotFilterMenu, PivotOptionsDialog, PivotPlaceDialog, ValueFieldDialog, type PivotPlace } from './PivotDialogs';
import { PivotPane } from './PivotPane';
import { usePreferences } from '../../app/preferences';

type Ref = { sheet: string; id: string };
type PivotDialog =
  | { kind: 'place'; mode: 'create' | 'source' | 'move'; ref: Ref | null; source: string; location: string; chart?: boolean }
  | ({ kind: 'value'; index: number } & Ref)
  | ({ kind: 'field'; level: string } & Ref)
  | ({ kind: 'options' | 'rename' | 'delete' } & Ref)
  | ({ kind: 'filter'; levels: string[]; anchor: { x: number; y: number } | null } & Ref)
  | null;

/** En el teléfono la lista de campos no se abre sola (taparía la hoja): se abre al crear la tabla dinámica o con el
 * comando «Lista de campos». */
const narrow = () => typeof window !== 'undefined' && typeof window.matchMedia === 'function' && window.matchMedia('(max-width: 767.98px)').matches;

/**
 * Las tablas dinámicas en la página del libro: Insertar → Tabla dinámica, «Resumir con tabla dinámica», las pestañas
 * «Analizar» y «Diseño» de tabla dinámica (con la celda activa dentro de una), la lista de campos, los botones de la
 * hoja (contraer, expandir y filtrar) y sus cuadros de diálogo. Cada cambio es una operación del libro (con deshacer);
 * el servidor calcula la tabla dinámica y escribe sus celdas.
 */
export function usePivots(o: {
  workbookId: string;
  wb: Workbook | null;
  sheets: SheetMeta[];
  sheet: SheetMeta | undefined;
  target: Pos;
  rect: Rect;
  readOnly: boolean;
  activeTable: Table | undefined;
  send: (ops: Op[]) => Promise<OpsResult>;
  notify: (message: string) => void;
  describeError: (e: unknown) => string;
  focusGrid: () => void;
  goTo: (sheet: string, range: [number, number, number, number]) => void;
  /** Insertar → Gráfico dinámico con la celda activa en una tabla dinámica: el cuadro de tipos de gráfico. */
  onPivotChart: (p: Pivot) => void;
  /** El gráfico dinámico vacío que se crea junto con una tabla dinámica nueva (en `sheet`, o «new»). */
  pivotChartOp: (sheet: string, pivotId: string, r: number, c: number) => Op;
}) {
  const { t } = usePreferences();
  const s = t.sheets.pivots;
  const { workbookId, sheets, sheet, target, readOnly, send, notify, describeError } = o;
  const [paneOn, setPaneOn] = useState(() => !narrow());
  const [dialog, setDialog] = useState<PivotDialog>(null);
  const [busy, setBusy] = useState(false);
  const active = pivotAt(sheet, target.r, target.c);
  const marks = useMemo(() => marksOf(sheet), [sheet]);
  const find = (ref: Ref): Pivot | undefined => pivotsOf(sheets.find((x) => x.id === ref.sheet)).find((p) => p.id === ref.id);
  const fail = (e: unknown) => notify(describeError(e));
  const close = () => {
    setDialog(null);
    o.focusGrid();
  };

  /** Guarda la tabla dinámica (el servidor la vuelve a calcular y escribe sus celdas). */
  const put = async (sheetId: string, next: Pivot, overwrite = false) => {
    setBusy(true);
    try {
      return await send([putOp(sheetId, next, overwrite)]);
    } finally {
      setBusy(false);
    }
  };
  const change = (sheetId: string, next: Pivot) => void put(sheetId, next).catch(fail);

  // ---- crear, cambiar el origen y mover

  const openCreate = async (fromTable: boolean, chart = false) => {
    if (!sheet || readOnly) return;
    const location = selectionRef(sheet.name, { r0: target.r, c0: target.c, r1: target.r, c1: target.c }).slice(1);
    const table = fromTable || o.activeTable ? o.activeTable : undefined;
    if (table) return setDialog({ kind: 'place', mode: 'create', ref: null, source: table.name, location, chart });
    // Como Excel: con una sola celda, la región de datos que la rodea; con un rango, ese rango.
    const one = o.rect.r0 === o.rect.r1 && o.rect.c0 === o.rect.c1;
    let source = '';
    try {
      const reg = await sheetsApi.region(workbookId, sheet.id, o.rect, one);
      if (!reg.empty) {
        const [r0, c0, r1, c1] = reg.range;
        source = selectionRef(sheet.name, { r0, c0, r1, c1 });
      }
    } catch {
      source = '';
    }
    setDialog({ kind: 'place', mode: 'create', ref: null, source, location, chart });
  };
  const savePlace = async (d: Extract<PivotDialog, { kind: 'place' }>, q: { source: string; place: PivotPlace | null }, overwrite: boolean) => {
    if (d.mode === 'create' && q.place) {
      const name = nextPivotName(sheets, s.defaultName);
      const p = newPivot(q.source, q.place.r, q.place.c, name);
      const ops: Op[] = q.place.sheet === 'new' ? [{ type: 'sheet_add' }, putOp('new', p, overwrite)] : [putOp(q.place.sheet, p, overwrite)];
      if (d.chart) ops.push(o.pivotChartOp(q.place.sheet, p.id, q.place.r, q.place.c)); // con su gráfico, en el mismo cambio
      const res = await send(ops);
      const where = q.place.sheet === 'new' ? res.new_sheet : q.place.sheet;
      if (where) o.goTo(where, [q.place.r, q.place.c, q.place.r, q.place.c]);
      setPaneOn(true);
      notify(interpolate(d.chart ? s.createdChart : s.created, { name }));
      return;
    }
    const p = d.ref ? find(d.ref) : undefined;
    if (!p || !d.ref) return;
    if (d.mode === 'source') {
      await put(d.ref.sheet, { ...p, source: q.source }, overwrite);
      notify(interpolate(s.saved, { name: p.name }));
      return;
    }
    if (!q.place) return;
    // Mover: en la misma hoja cambia su esquina; a otra hoja (o a una nueva), sale de esta y entra en aquella.
    const moved = { ...p, r: q.place.r, c: q.place.c };
    const ops: Op[] = q.place.sheet === d.ref.sheet
      ? [putOp(d.ref.sheet, moved, overwrite)]
      : [{ type: 'pivot_delete', sheet: d.ref.sheet, ids: [p.id] }, ...(q.place.sheet === 'new' ? [{ type: 'sheet_add' } as Op] : []), putOp(q.place.sheet, moved, overwrite)];
    const res = await send(ops);
    const where = q.place.sheet === 'new' ? res.new_sheet : q.place.sheet;
    if (where) o.goTo(where, [q.place.r, q.place.c, q.place.r, q.place.c]);
    const ref = `${q.place.sheet === 'new' ? '' : `${sheets.find((x) => x.id === q.place!.sheet)?.name ?? ''}!`}${a1(q.place.r, q.place.c)}`;
    notify(interpolate(s.moved, { name: p.name, ref }));
  };

  // ---- comandos (menús)

  /** El nivel (campo) de la celda activa: un elemento, un encabezado o un filtro de la tabla dinámica. */
  const activeLevel = (): string | null => {
    const m = marks.get(`${target.r}:${target.c}`);
    if (!m || m.mark.kind === 'placeholder') return null;
    if (m.mark.kind === 'head') return headLevels(m.pivot, m.mark.level)[0] ?? null;
    return m.mark.level;
  };
  const refreshText = (before: SheetMeta[], res: OpsResult) => {
    // Los campos que ya no están en el origen se quitan al actualizar (como Excel): se avisa cuáles.
    const used = (list: SheetMeta[]) => new Set(list.flatMap((x) => pivotsOf(x).flatMap((p) => [...p.rows, ...p.cols, ...p.filters, ...p.values.map((v) => v.field)])));
    const after = used(res.sheets);
    const gone = [...used(before)].filter((f) => f !== VALUES && !after.has(f));
    const done = interpolate(s.refreshed, { n: res.info?.pivots_refreshed ?? 0 });
    return gone.length ? `${done} ${interpolate(s.dropped, { fields: gone.join(', ') })}` : done;
  };

  const command = (id: PivotCommand) => {
    if (id === 'pivotTable' || id === 'summarizePivot') return void openCreate(id === 'summarizePivot');
    if (id === 'pivotChart') {
      // Como Excel: dentro de una tabla dinámica, su gráfico; sobre datos, una tabla dinámica nueva con su gráfico.
      if (readOnly) return;
      if (active) return o.onPivotChart(active);
      return void openCreate(false, true);
    }
    if (id === 'pivotFieldList') return setPaneOn((on) => !on);
    if (id === 'pivotRefreshAll') {
      if (readOnly) return;
      const before = sheets;
      return void send([{ type: 'pivot_refresh' }]).then((res) => notify(refreshText(before, res)), fail);
    }
    const p = active;
    if (!sheet || !p) return notify(s.needPivot);
    if (readOnly) return;
    const ref: Ref = { sheet: sheet.id, id: p.id };
    const patch = (x: Partial<Pivot>) => change(sheet.id, { ...p, ...x });
    // Subtotales de todos los campos de filas y columnas (Diseño → Subtotales).
    const subtotalsAll = (on: boolean, top: boolean) => {
      let next: Pivot = { ...p, subtotals_top: top };
      for (const f of [...p.rows, ...p.cols]) if (f !== VALUES) for (const l of levelsOf(p, f)) next = setOptions(next, l, { subtotals: on });
      change(sheet.id, next);
    };
    switch (id) {
      case 'pivotRename':
        return setDialog({ kind: 'rename', ...ref });
      case 'pivotOptions':
        return setDialog({ kind: 'options', ...ref });
      case 'pivotFieldSettings': {
        const level = activeLevel();
        return level ? setDialog({ kind: 'field', level, ...ref }) : notify(s.needField);
      }
      case 'pivotExpandField':
      case 'pivotCollapseField': {
        const level = activeLevel();
        if (!level) return notify(s.needField);
        const collapse = id === 'pivotCollapseField';
        const done = () => notify(interpolate(collapse ? s.collapsed : s.expanded, { name: fieldOfLevel(level) }));
        if (!collapse) return void put(sheet.id, setOptions(p, level, { collapsed: [] })).then(done, fail);
        return void sheetsApi.pivotItems(workbookId, sheet.id, p.id, level)
          .then((res) => put(sheet.id, setOptions(p, level, { collapsed: res.items.map((x) => x.key) })))
          .then(done, fail);
      }
      case 'pivotRefresh': {
        const before = sheets;
        return void send([{ type: 'pivot_refresh', sheet: sheet.id, ids: [p.id] }]).then((res) => notify(refreshText(before, res)), fail);
      }
      case 'pivotChangeSource':
        return setDialog({ kind: 'place', mode: 'source', ref, source: p.source, location: '' });
      case 'pivotMove':
        return setDialog({ kind: 'place', mode: 'move', ref, source: p.source, location: selectionRef(sheet.name, { r0: p.r, c0: p.c, r1: p.r, c1: p.c }).slice(1) });
      case 'pivotClear':
        return void put(sheet.id, { ...p, rows: [], cols: [], values: [], filters: [], fields: {} }).then(() => notify(interpolate(s.cleared, { name: p.name })), fail);
      case 'pivotDelete':
        return setDialog({ kind: 'delete', ...ref });
      case 'pivotHeaders':
        return patch({ headers: !p.headers });
      case 'pivotSubtotalsOff':
        return subtotalsAll(false, p.subtotals_top);
      case 'pivotSubtotalsBottom':
        return subtotalsAll(true, false);
      case 'pivotSubtotalsTop':
        return subtotalsAll(true, true);
      // Como Excel: «solo filas» es la columna de totales de cada fila (a la derecha); «solo columnas», la fila de abajo.
      case 'pivotGrandOff':
        return patch({ grand_rows: false, grand_cols: false });
      case 'pivotGrandOn':
        return patch({ grand_rows: true, grand_cols: true });
      case 'pivotGrandRows':
        return patch({ grand_rows: false, grand_cols: true });
      case 'pivotGrandCols':
        return patch({ grand_rows: true, grand_cols: false });
      case 'pivotCompact':
        return patch({ form: 'compact' });
      case 'pivotOutline':
        return patch({ form: 'outline' });
      case 'pivotTabular':
        return patch({ form: 'tabular' });
      case 'pivotStyleLight':
        return patch({ style: 'PivotStyleLight16' });
      case 'pivotStyleMedium':
        return patch({ style: 'PivotStyleMedium9' });
      case 'pivotStyleNone':
        return patch({ style: 'none' });
    }
  };

  /** Las casillas y opciones marcadas de las pestañas de tabla dinámica. */
  const checked: Record<string, boolean> = {};
  if (active) {
    const levels = [...active.rows, ...active.cols].filter((f) => f !== VALUES).flatMap((f) => levelsOf(active, f));
    const anySub = levels.some((l) => optionsOf(active, l).subtotals);
    Object.assign(checked, {
      pivotFieldList: paneOn, pivotHeaders: active.headers,
      pivotSubtotalsOff: levels.length > 0 && !anySub, pivotSubtotalsBottom: anySub && !active.subtotals_top, pivotSubtotalsTop: anySub && active.subtotals_top,
      pivotGrandOff: !active.grand_rows && !active.grand_cols, pivotGrandOn: active.grand_rows && active.grand_cols,
      pivotGrandRows: !active.grand_rows && active.grand_cols, pivotGrandCols: active.grand_rows && !active.grand_cols,
      pivotCompact: active.form === 'compact', pivotOutline: active.form === 'outline', pivotTabular: active.form === 'tabular',
      pivotStyleLight: active.style === 'PivotStyleLight16', pivotStyleMedium: active.style === 'PivotStyleMedium9', pivotStyleNone: active.style === 'none',
    });
  }

  // ---- los botones de la hoja

  const labelOf = (m: PlacedMark): GridPivotMark | undefined => {
    const { mark, pivot } = m;
    // «{name}» lo cambia la cuadrícula por el texto de la celda (el elemento como se ve).
    if (mark.kind === 'item') return { kind: 'toggle', collapsed: mark.collapsed, label: mark.collapsed ? s.expand : s.collapse };
    if (mark.kind === 'filter' || mark.kind === 'head') {
      const levels = mark.kind === 'head' ? headLevels(pivot, mark.level) : [mark.level];
      if (!levels.length) return undefined;
      const on = isFiltered(pivot, levels);
      const name = mark.level === 'rows' ? s.areas.rows : mark.level === 'cols' ? s.areas.cols : fieldOfLevel(mark.level);
      return { kind: 'menu', active: on, label: interpolate(on ? s.filterButtonActive : s.filterButton, { name }) };
    }
    return undefined;
  };
  const grid: GridPivots | null = marks.size ? {
    at: (r, c) => {
      const m = marks.get(`${r}:${c}`);
      return m ? labelOf(m) : undefined;
    },
    boxes: [...marks.values()].filter((m) => m.mark.kind === 'placeholder').flatMap((m) => {
      const b = pivotRect(m.pivot);
      return b ? [{ rect: { ...b, r0: m.r }, text: interpolate(s.placeholder, { name: m.pivot.name }) }] : [];
    }),
    readOnly,
    onToggle: (r, c) => {
      const m = marks.get(`${r}:${c}`);
      if (!sheet || readOnly || m?.mark.kind !== 'item') return;
      change(sheet.id, toggleItem(m.pivot, m.mark.level, m.mark.key, !m.mark.collapsed));
    },
    onMenu: (r, c, box) => {
      const m = marks.get(`${r}:${c}`);
      if (!sheet || readOnly || !m || (m.mark.kind !== 'filter' && m.mark.kind !== 'head')) return;
      const levels = m.mark.kind === 'head' ? headLevels(m.pivot, m.mark.level) : [m.mark.level];
      if (levels.length) setDialog({ kind: 'filter', sheet: sheet.id, id: m.pivot.id, levels, anchor: { x: box.left, y: box.bottom } });
    },
  } : null;

  // ---- lo que se dibuja (panel y diálogos)

  let ui: ReactNode = null;
  const d = dialog;
  const dp = d && d.kind !== 'place' ? find(d) : undefined;
  if (d?.kind === 'place') {
    ui = (
      <PivotPlaceDialog mode={d.mode} chart={d.chart} workbookId={workbookId} sheets={sheets} current={sheet?.id ?? ''} initialSource={d.source} initialLocation={d.location}
        describeError={describeError} save={(q, overwrite) => savePlace(d, q, overwrite)} onClose={close} />
    );
  } else if (d && dp) {
    const save = (next: Pivot) => put(d.sheet, next).then(() => undefined);
    if (d.kind === 'value' && dp.values[d.index]) {
      ui = <ValueFieldDialog pivot={dp} index={d.index} describeError={describeError} onClose={close} save={(x) => save(setValue(dp, d.index, x))} />;
    } else if (d.kind === 'field') {
      ui = <FieldSettingsDialog pivot={dp} level={d.level} describeError={describeError} onClose={close} save={save} />;
    } else if (d.kind === 'options') {
      ui = <PivotOptionsDialog pivot={dp} describeError={describeError} onClose={close} save={(x) => save({ ...dp, ...x })} />;
    } else if (d.kind === 'filter') {
      ui = (
        <PivotFilterMenu workbookId={workbookId} sheetId={d.sheet} pivot={dp} levels={d.levels} anchor={d.anchor} describeError={describeError} onClose={close}
          apply={(level, hidden) => save(setOptions(dp, level, { hidden }))} sort={(level, order) => save(setOptions(dp, level, { sort: order, sort_by: null }))} />
      );
    } else if (d.kind === 'rename') {
      ui = (
        <PromptDialog label={s.renamePrompt} initial={dp.name} onClose={close}
          onOk={(v) => {
            const name = v.trim();
            if (name && name !== dp.name) void save({ ...dp, name }).then(() => notify(interpolate(s.saved, { name })), fail);
          }} />
      );
    } else if (d.kind === 'delete') {
      ui = (
        <ConfirmDialog message={interpolate(s.deleteConfirm, { name: dp.name })} onClose={close}
          onOk={() => void send([{ type: 'pivot_delete', sheet: d.sheet, ids: [dp.id] }]).then(() => notify(interpolate(s.deleted, { name: dp.name })), fail)} />
      );
    }
  }
  const pane = active && sheet && paneOn && (
    <PivotPane key={active.id} pivot={active} readOnly={readOnly} busy={busy} change={(next) => change(sheet.id, next)}
      onValueSettings={(index) => setDialog({ kind: 'value', sheet: sheet.id, id: active.id, index })}
      onFieldSettings={(field) => setDialog({ kind: 'field', sheet: sheet.id, id: active.id, level: levelsOf(active, field).at(-1) ?? field })}
      onClose={() => {
        setPaneOn(false);
        o.focusGrid();
      }} />
  );

  return {
    active,
    contextual: active ? (['pivotAnalyze', 'pivotDesign'] as const) : ([] as const),
    checked,
    command,
    grid,
    ui: <>{pane}{ui}</>,
  };
}
