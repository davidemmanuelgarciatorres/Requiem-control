import { useState, type ReactNode } from 'react';
import { usePreferences } from '../../app/preferences';
import { ApiError } from '../../lib/api';
import { interpolate } from '../../lib/format';
import { sheetsApi } from './api';
import type { DataCommand } from './commands';
import { ConsolidateDialog, type ConsolidateOptions } from './ConsolidateDialog';
import { CleanupDialog, ColumnStatsDialog, RemoveDuplicatesDialog } from './DataToolDialogs';
import type { Pos } from './Grid';
import { absRange, area, rectLabel, toList } from './model/a1';
import { filteredOut, filteredRowsOf, parseSheetRange, sheetRangeText } from './model/filter';
import { learn, run as runProgram } from './model/flashfill';
import { formatValue } from './model/numfmt';
import { dataBeside, rectOf } from './model/sort';
import type { Table } from './model/tables';
import type { Cell, CleanFix, Op, OpsResult, Rect, SheetMeta, Workbook } from './model/types';
import { TextToColumnsDialog, type SplitOptions, type ToolAnswer } from './TextToColumnsDialog';

type ToolDialog =
  | { kind: 'dedupe'; sheet: string; rect: Rect; header: boolean; table: boolean; labels: string[]; beside: boolean }
  | { kind: 'split'; sheet: string; rect: Rect; title: string; texts: string[] }
  | { kind: 'cleanup'; sheet: string; rect: Rect }
  | { kind: 'stats'; sheet: string; col: number; r0: number; r1: number }
  | { kind: 'consolidate'; sheet: string; reference: string; dest: string }
  | null;

/** Filas que revisa Relleno rápido de una vez y ejemplos que usa para aprender. */
const FLASH_ROWS = 10_000;
const FLASH_EXAMPLES = 12;
const PREVIEW_ROWS = 6;

/**
 * Las herramientas de datos en la página del libro: Quitar duplicados, Texto en columnas, Recortar espacios, Limpieza
 * automática, Estadísticas de columna, Consolidar y Relleno rápido, con sus cuadros. Cada cambio es una operación del
 * libro (con deshacer).
 */
export function useDataTools(o: {
  workbookId: string;
  wb: Workbook | null;
  sheets: SheetMeta[];
  sheet: SheetMeta | undefined;
  target: Pos;
  rect: Rect;
  areas: Rect[];
  readOnly: boolean;
  activeTable: Table | undefined;
  send: (ops: Op[]) => Promise<OpsResult>;
  notify: (message: string) => void;
  describeError: (e: unknown) => string;
  focusGrid: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets;
  const { workbookId: id, wb, sheets, sheet, target, rect, areas, readOnly, activeTable, send, notify, describeError } = o;
  const [dialog, setDialog] = useState<ToolDialog>(null);
  const rows = sheet?.row_count ?? 1;
  const cols = sheet?.col_count ?? 1;
  const fail = (e: unknown) => notify(describeError(e));
  const close = () => {
    setDialog(null);
    o.focusGrid();
  };
  const cellRect: Rect = { r0: target.r, c0: target.c, r1: target.r, c1: target.c };
  const one = area(rect) === 1;
  const shown = (x: Cell | undefined) => (x?.v && wb ? formatValue(x.v, x.s?.nf, wb.settings) : '');

  const openDedupe = async (sh: string, given?: Rect) => {
    if (activeTable && !given) {
      const [r0, c0, r1, c1] = activeTable.range;
      const box = { r0, c0, r1: r1 - (activeTable.totals ? 1 : 0), c1 };
      const { labels } = await sheetsApi.region(id, sh, box, false);
      return setDialog({ kind: 'dedupe', sheet: sh, rect: box, header: activeTable.header, table: true, labels, beside: false });
    }
    const wide = await sheetsApi.region(id, sh, given ?? (one ? cellRect : rect), true);
    const region = one && !given ? wide : await sheetsApi.region(id, sh, given ?? rect, false);
    if (region.empty) return notify(s.dedupe.nothing);
    const box = rectOf(region.range);
    setDialog({ kind: 'dedupe', sheet: sh, rect: box, header: region.header, table: false, labels: region.labels, beside: dataBeside(box, rectOf(wide.range)) });
  };
  const runDedupe = async (d: { sheet: string; rect: Rect }, header: boolean, columns: number[]): Promise<string | null> => {
    try {
      const { info } = await send([{ type: 'remove_duplicates', sheet: d.sheet, range: toList(d.rect), columns, header }]);
      close();
      notify(info?.removed ? interpolate(s.dedupe.done, { removed: info.removed, unique: info.unique ?? 0 }) : s.dedupe.none);
      return null;
    } catch (e) {
      return describeError(e);
    }
  };

  const openSplit = async (sh: string, title: string) => {
    if (rect.c0 !== rect.c1) return notify(s.errors['sheet.split_one_column']);
    const { cells } = await sheetsApi.cells(id, sh, { ...rect, r1: Math.min(rect.r1, rect.r0 + 499) });
    const texts = cells.map(shown).filter(Boolean).slice(0, PREVIEW_ROWS);
    if (!texts.length) return notify(s.textcols.nothing);
    setDialog({ kind: 'split', sheet: sh, rect, title, texts });
  };
  /** El destino escrito en un cuadro: una celda de la hoja donde se abrió. */
  const destOf = (text: string, sh: string): [number, number] | null => {
    const got = parseSheetRange(text, sheets, sh);
    return got?.sheet === sh ? [got.rect.r0, got.rect.c0] : null;
  };
  const answerTo = (e: unknown, code: string): ToolAnswer => (e instanceof ApiError && e.code === code ? { overwrite: true } : { error: describeError(e) });
  const runSplit = async (d: { sheet: string; rect: Rect }, { dest, ...x }: SplitOptions): Promise<ToolAnswer> => {
    const to = destOf(dest, d.sheet);
    if (!to) return { error: s.badDest };
    try {
      const { info } = await send([{ type: 'text_to_columns', sheet: d.sheet, range: toList(d.rect), dest: to, ...x }]);
      close();
      notify(interpolate(s.textcols.done, { rows: info?.split_rows ?? 0, cols: info?.split_cols ?? 0 }));
      return null;
    } catch (e) {
      return answerTo(e, 'sheet.split_overwrite');
    }
  };

  const clean = async (sh: string, ranges: Rect[], fixes: CleanFix[]): Promise<boolean> => {
    try {
      const { info } = await send([{ type: 'clean_text', sheet: sh, ranges: ranges.map(toList), fixes }]);
      notify(info?.cleaned ? interpolate(s.cleanup.done, { n: info.cleaned }) : s.cleanup.none);
      return true;
    } catch (e) {
      fail(e);
      return false;
    }
  };
  /** El bloque de datos de la selección (con una celda, el que la rodea). */
  const regionOf = (sh: string) => sheetsApi.region(id, sh, one ? cellRect : rect, one);

  const openConsolidate = (sh: string) => {
    const at = sheetRangeText({ sheet: sh, rect: cellRect }, sheets, sh);
    setDialog({ kind: 'consolidate', sheet: sh, reference: one ? '' : sheetRangeText({ sheet: sh, rect }, sheets, sh), dest: at });
  };
  const runConsolidate = async (sh: string, x: ConsolidateOptions): Promise<ToolAnswer> => {
    const at = destOf(x.dest, sh);
    if (!at) return { error: s.badDest };
    try {
      const { info } = await send([{
        type: 'consolidate', sheet: sh, at, function: x.function, top: x.top, left: x.left, replace: x.replace,
        sources: x.sources.map((y) => ({ sheet: y.sheet, range: toList(y.rect) })),
      }]);
      const [h, w] = info?.consolidated ?? [0, 0];
      if (!h || !w) return { error: s.consolidate.nothing };
      close();
      notify(interpolate(s.consolidate.done, { range: rectLabel({ r0: at[0], c0: at[1], r1: at[0] + h - 1, c1: at[1] + w - 1 }, rows, cols) }));
      return null;
    } catch (e) {
      return answerTo(e, 'sheet.consolidate_overwrite');
    }
  };

  /** Ctrl+E: aprende de lo ya escrito en la columna de la celda activa y llena las filas vacías del mismo bloque. */
  const flashFill = async (sh: SheetMeta) => {
    const region = await sheetsApi.region(id, sh.id, cellRect, true);
    const box = rectOf(region.range);
    const col = target.c;
    if (region.empty || box.c0 === box.c1 || col < box.c0 || col > box.c1) return notify(s.flash.noExample);
    const r0 = box.r0 + (region.header ? 1 : 0);
    if (box.r1 - r0 >= FLASH_ROWS) return notify(interpolate(s.flash.tooMany, { n: FLASH_ROWS.toLocaleString() }));
    const { cells, truncated } = await sheetsApi.cells(id, sh.id, { ...box, r0 });
    if (truncated) return notify(interpolate(s.flash.tooMany, { n: FLASH_ROWS.toLocaleString() }));
    const byRow = new Map<number, Map<number, Cell>>();
    for (const x of cells) {
      if (!byRow.has(x.r)) byRow.set(x.r, new Map());
      byRow.get(x.r)!.set(x.c, x);
    }
    const hidden = filteredRowsOf(sh);
    const lines = [...byRow].sort(([a], [b]) => a - b).map(([r, got]) => ({
      r, cell: got.get(col), output: shown(got.get(col)), row: Array.from({ length: box.c1 - box.c0 + 1 }, (_, k) => (box.c0 + k === col ? '' : shown(got.get(box.c0 + k)))),
    }));
    let examples = lines.filter((x) => x.output).slice(0, FLASH_EXAMPLES);
    const todo = lines.filter((x) => !x.cell?.i && x.row.some(Boolean) && !filteredOut(hidden, x.r));
    if (!examples.length) return notify(s.flash.noExample);
    if (!todo.length) return notify(s.flash.nothing);
    let program = learn(examples);
    // Si la primera fila no cuadra con los demás ejemplos, son los títulos («Nombre» → «Inicial»): se intenta sin ella.
    if (!program && examples[0]!.r === r0 && examples.length > 1) {
      examples = examples.slice(1);
      program = learn(examples);
    }
    if (!program) return notify(s.flash.noPattern);
    // Si los ejemplos son números de verdad, lo demás también; si son texto («007»), se queda como texto.
    const typed = examples.every((x) => x.cell?.v?.t === 'n');
    const filled = todo.flatMap((x) => {
      const text = runProgram(program, x.row);
      return text ? [{ r: x.r, c: col, input: typed || !/^[\s\d=+\-$.,('#]|^(true|false|verdadero|falso)$|^(mx|us)\$/i.test(text) ? text : `'${text}` }] : [];
    });
    if (!filled.length) return notify(s.flash.noPattern);
    await send([{ type: 'set_cells', sheet: sh.id, cells: filled }]);
    notify(interpolate(s.flash.done, { n: filled.length }));
  };

  const command = (name: DataCommand) => {
    if (!sheet || (readOnly && name !== 'columnStats')) return;
    const sh = sheet.id;
    const jobs: Record<DataCommand, () => Promise<unknown> | void> = {
      removeDuplicates: () => openDedupe(sh),
      textToColumns: () => openSplit(sh, s.cmd.textToColumns),
      splitText: () => openSplit(sh, s.cmd.splitText),
      trimSpaces: () => clean(sh, areas, ['trim']),
      autoClean: async () => {
        const region = await regionOf(sh);
        if (region.empty) return notify(s.cleanup.nothing);
        setDialog({ kind: 'cleanup', sheet: sh, rect: rectOf(region.range) });
      },
      columnStats: async () => {
        const region = await regionOf(sh);
        const box = rectOf(region.range);
        setDialog({ kind: 'stats', sheet: sh, col: target.c, r0: box.r0 + (region.header ? 1 : 0), r1: box.r1 });
      },
      consolidate: () => openConsolidate(sh),
      flashFill: () => flashFill(sheet),
    };
    void Promise.resolve(jobs[name]()).catch(fail);
  };

  const d = dialog && dialog.sheet === sheet?.id ? dialog : null;
  let ui: ReactNode = null;
  if (d?.kind === 'dedupe') {
    ui = <RemoveDuplicatesDialog {...d} run={(header, columns) => runDedupe(d, header, columns)} onClose={close} />;
  } else if (d?.kind === 'split') {
    ui = <TextToColumnsDialog title={d.title} texts={d.texts} dest={absRange({ ...d.rect, r1: d.rect.r0 })} run={(x) => runSplit(d, x)} onClose={close} />;
  } else if (d?.kind === 'cleanup') {
    ui = (
      <CleanupDialog workbook={id} sheet={d.sheet} rect={d.rect} rows={rows} cols={cols} fix={(f) => clean(d.sheet, [d.rect], [f])}
        dedupe={() => void openDedupe(d.sheet, d.rect).catch(fail)} onClose={close} />
    );
  } else if (d?.kind === 'stats') {
    ui = <ColumnStatsDialog workbook={id} sheet={d.sheet} col={d.col} r0={d.r0} r1={d.r1} cols={cols} onClose={close} />;
  } else if (d?.kind === 'consolidate') {
    ui = <ConsolidateDialog sheets={sheets} current={d.sheet} reference={d.reference} dest={d.dest} run={(x) => runConsolidate(d.sheet, x)} onClose={close} />;
  }
  return { command, ui };
}
