import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { CircleAlert, FileSpreadsheet, X } from 'lucide-react';
import { useAuth } from '../../app/auth';
import { usePreferences } from '../../app/preferences';
import { ErrorState, Skeleton } from '../../components/ui/States';
import { ApiError } from '../../lib/api';
import { interpolate } from '../../lib/format';
import { errorMessage } from '../auth/errors';
import { PageHeader } from '../modules/PageHeader';
import { sheetsApi } from './api';
import { FormulaBar, MenuBar, PromptDialog, READ_ONLY_OK, SheetTabs, StatusBar, Toolbar, type BorderKind, type Stats } from './Chrome';
import {
  availableHandlers, defaultShift, shiftOps, SINGLE_AREA_ONLY, wholeLines, type ChartAction, type CommandContext, type ObjectAction, type OutlineAction, type ShiftChoice, type ShiftMode,
  type TableOption,
} from './commands';
import { ChartTypeDialog, SelectDataDialog, seriesForRange } from './ChartDialog';
import { chartImage, type ChartText } from './ChartView';
import type { ChartCtx } from './DrawingLayer';
import { FormatPanel, IconGallery, SelectionPane, ShapeGallery } from './DrawingPanels';
import {
  CHART_H, CHART_W, guessLayout, newChart, newPivotChart, recommended as recommendCharts, rangeRef, seriesFrom, VARIANTS, variantById, variantOf, withVariant,
  type ChartFields, type Layout,
} from './model/charts';
import { newId, nextName, objectsOf, type ChartDrawing, type ShapeName } from './model/drawings';
import { pivotsOf, putOp as pivotPutOp, type Pivot } from './model/pivots';
import { useChartData } from './useChartData';
import { pickImage, useDrawings, type DrawingLabels } from './useDrawings';
import { CellStyleGallery } from './CellStyleGallery';
import { CondFormatMenu, CondQuickDialog, type QuickKind } from './CondFormatMenu';
import { CondManager } from './CondManager';
import { CondRuleDialog } from './CondRuleDialog';
import { ConfirmDialog, ContextMenu, HistoryDialog, InfoDialog, NumberFormatDialog, SettingsDialog, ShortcutsDialog, type MenuEntry } from './Dialogs';
import { ExportDialog, ImportDialog } from './FileDialogs';
import { EMPTY_FIND, FindPanel, type FindMemory, type FindMode } from './FindPanel';
import { FilterMenu } from './FilterMenu';
import { ErrorCheckDialog, errorHelp, FunctionDialog, TraceDialog } from './FormulaDialogs';
import { EvaluateDialog } from './EvaluateDialog';
import { GoToSpecialDialog } from './GoToSpecialDialog';
import { CustomViewsDialog, viewKey } from './CustomViewsDialog';
import { SymbolDialog } from './SymbolDialog';
import { AccessibilityDialog } from './AccessibilityDialog';
import { AlternatingColorsDialog } from './AlternatingColorsDialog';
import { bandingOps, bandRulesIn, type Banding } from './model/banding';
import { DEFAULT_SPECIAL, specialRequest, toRects, type SpecialChoice } from './model/special';
import { useToast } from './useToast';
import { WatchPanel } from './WatchPanel';
import { NameManagerDialog } from './NameDialogs';
import { OrientationDialog } from './OrientationDialog';
import { PageSetupDialog, PrintPreviewDialog } from './PrintDialogs';
import { ShiftCellsDialog } from './ShiftCellsDialog';
import { GroupDialog, OutlineSettingsDialog, SubtotalDialog } from './OutlineDialogs';
import { defaultSubtotal, hasOutline, hideTarget, showTarget, subtotalOp, summaryAfter, type OutlineAxis, type SubtotalSpec } from './model/outline';
import { SortDialog, SortWarningDialog } from './SortDialog';
import { SpellingDialog } from './SpellingDialog';
import { CreateTableDialog, ResizeTableDialog, TableStyleGallery, useStyleName } from './TableDialogs';
import { ValidationAlert, ValidationConfirm, ValidationDialog, ValidationList, type ListAnchor } from './ValidationDialogs';
import { selRect, type Editing, type Move, type Pos, type Selection } from './Grid';
import { SplitView, type SplitLabels } from './SplitView';
import { splitAt, type SplitState } from './model/split';
import { axes, DEFAULT_ROW_HEIGHT } from './layout';
import { neededHeight, neededWidth, rowHeightFor } from './measure';
import { a1, area, colLetters, contains, key, MAX_COLS, MAX_ROWS, parseRange, rectLabel, toList } from './model/a1';
import {
  advancedFilterOp, filterApplyOp, filterColumnOp, filterCounts, filteredOut, filteredRowsOf, filterOf, filterRect, filterToggleOp, hiddenRowsOf, isFiltering,
  sheetRangeText, type AdvancedRequest, type AutoFilter,
  type FilterValues,
} from './model/filter';
import { blankSpec, rulesIn as cfRulesIn, rulesOf as cfRulesOf, specOf as cfSpecOf, type CfRule, type CfSpec } from './model/condformat';
import { autosumRange, setAllRefs, type FunctionInfo } from './model/formula';
import { formatValue } from './model/numfmt';
import { findName, isValidName, nameTarget, quoteSheet, selectionRef, visibleNames } from './model/names';
import { fullSetup, paginate, printRange, sizesOf } from './model/print';
import {
  DEFAULT_TABLE_STYLE, filtersOf, hasFilterButtons, subtotalFormula, TOTAL_CHOICES, tableAt, tableFilterOf, tableRect, tablesOf, totalChoiceOf,
  totalsCellAt, type Table,
} from './model/tables';
import { cellStylePatch } from './model/cellStyles';
import { MAX_COPY, optimisticStyle } from './model/paste';
import { clampSelection, fromAreas, fromFound, selAreas, stepInAreas } from './model/areas';
import { dataBeside, rectOf, sortOp, type SortRegion, type SortSpec } from './model/sort';
import AdvancedFilterDialog from './AdvancedFilterDialog';
import LinkDialog, { draftFrom, type LinkDraft } from './LinkDialog';
import { linkLabel, placeTarget, safeHref } from './model/links';
import type { Cell, CellLink, ExportFormat, Op, OpsResult, Rect, SheetMeta, StylePatch, WorkbookSettings } from './model/types';
import {
  BLANK_RULE, covers, firstCellIn, hasList, inputTip, ruleAt, ruleRects, rulesIn, rulesOf, specOf, type ErrorStyle, type ListChoice, type RuleSpec,
  type ValidationRule,
} from './model/validation';
import { useClipboard } from './useClipboard';
import { rememberFunction, useFunctions } from './useFunctions';
import { useCondMarks } from './useCondMarks';
import { useAI } from './useAI';
import { useDataTools } from './useDataTools';
import { usePivots } from './usePivots';
import { useSlicers } from './useSlicers';
import { blockCount, useWorkbook } from './useWorkbook';

type DialogState =
  | { kind: 'chartInsert'; block: Rect; layout: Layout & { by: 'col' | 'row' }; at: Pos; recommended: string[] }
  /** Gráfico dinámico de una tabla dinámica (`slots`: cuántas series muestra ahora). */
  | { kind: 'chartPivot'; pivot: string; slots: number; at: Pos }
  | { kind: 'chartType' | 'chartData'; id: string }
  | { kind: 'prompt'; label: string; initial: string; onOk: (v: string) => void }
  | { kind: 'confirm'; message: string; onOk: () => void }
  | { kind: 'info' | 'history' | 'settings' | 'shortcuts' | 'numberFormat' | 'errors' | 'trace' | 'import' | 'importInto' | 'names' | 'defineName' | 'print' | 'orientation' }
  | { kind: 'pageSetup'; section?: 'page' | 'margins' | 'headerFooter' | 'sheet' }
  | { kind: 'export'; format?: ExportFormat }
  | { kind: 'functions'; family?: string }
  | { kind: 'evaluate'; sheet: string; name: string; r: number; c: number }
  | { kind: 'special' }
  | { kind: 'customViews' }
  | { kind: 'symbol' }
  | { kind: 'accessibility' }
  | { kind: 'spelling'; sheet: string; name: string }
  | { kind: 'banding'; sheet: string; rect: Rect }
  | { kind: 'sort'; sheet: string; region: SortRegion }
  | { kind: 'sortWarning'; sheet: string; mode: SortMode; sel: Rect; wide: SortRegion }
  /** La ventana de una columna del filtro de la hoja (`table` null) o del de una tabla. */
  | { kind: 'filter'; sheet: string; table: string | null; col: number; name: string; values: FilterValues; anchor: { x: number; y: number } | null }
  /** Datos → Filtro avanzado, con lo que se escribe al abrirlo (la lista y los criterios). */
  | { kind: 'advanced'; sheet: string; list: string; criteria: string; unique: boolean }
  | ValidationEdit
  | { kind: 'validationConfirm'; text: string; okLabel: string; onOk: () => void }
  | {
    kind: 'validationAlert'; sheet: string; r: number; c: number; value: string; style: ErrorStyle; title: string | null; text: string | null;
    /** Ctrl+Enter: las áreas donde iba lo escrito (aceptar lo escribe en todas). */
    all?: number[][];
  }
  | { kind: 'validationList'; sheet: string; r: number; c: number; items: ListChoice[]; truncated: boolean; current: string; anchor: ListAnchor | null }
  | { kind: 'cfMenu' }
  | ({ kind: 'cfQuick'; quick: QuickKind } & CfTarget)
  | ({ kind: 'cfRule'; mode: 'new' | 'edit'; id?: string; initial: CfSpec; back: boolean } & CfTarget)
  | { kind: 'cfManage' }
  | { kind: 'shiftCells'; mode: ShiftMode; sheet: string; rect: Rect; initial: ShiftChoice }
  /** Datos → Agrupar o Desagrupar sin filas ni columnas completas: ¿filas o columnas? */
  | { kind: 'group'; mode: 'group' | 'ungroup'; sheet: string; rect: Rect }
  | { kind: 'outlineSettings'; sheet: string }
  /** Datos → Subtotales: la lista (con su fila de encabezados), sus columnas y lo que propone el cuadro. */
  | { kind: 'subtotals'; sheet: string; list: Rect; columns: { index: number; name: string }[]; initial: SubtotalSpec }
  | { kind: 'tableStyles' }
  | { kind: 'cellStyles' }
  /** Insertar → Formas e Insertar → Íconos (las galerías). */
  | { kind: 'shapes' }
  | { kind: 'icons' }
  | { kind: 'link'; sheet: string; rect: Rect; draft: LinkDraft }
  | { kind: 'resizeTable'; sheet: string; id: string }
  | { kind: 'totalsList'; sheet: string; r: number; c: number; items: ListChoice[]; more: ListChoice; current: string; anchor: ListAnchor | null }
  | CreateTable
  | null;
/** Formato condicional: la hoja, las celdas donde se aplica la regla y la celda desde la que se escriben sus fórmulas. */
type CfTarget = { sheet: string; ranges: Rect[]; at: Pos };
/** Datos → Validación de datos: dónde se aplica, desde qué celda se escriben las fórmulas, lo que muestra al abrir y, si
 * la regla ya cubría la selección, todas sus celdas (para «Aplicar estos cambios a otras celdas con la misma configuración»). */
type ValidationEdit = { kind: 'validation'; sheet: string; ranges: Rect[]; at: Pos; initial: RuleSpec; same: Rect[] | null };
/** Insertar → Tabla o el segundo paso de «Dar formato como tabla»: la hoja, el estilo y lo que propone el cuadro. */
type CreateTable = { kind: 'createTable'; sheet: string; mode: 'insert' | 'format'; style: string | null; range: Rect; header: boolean };

/** Cada opción de estilo de tabla y el comando de Diseño de tabla que la cambia. */
const OPTION_COMMANDS: Record<TableOption, string> = {
  header: 'tableHeaderRow', totals: 'tableTotalRow', banded_rows: 'tableBandedRows', banded_cols: 'tableBandedCols', first_col: 'tableFirstCol', last_col: 'tableLastCol',
  filter_button: 'tableFilterButton',
};
/** Las casillas de Diseño de tabla, marcadas según la tabla activa (el botón de filtro solo se ve con encabezados). */
const tableChecks = (t: Table): Record<string, boolean> =>
  Object.fromEntries(Object.entries(OPTION_COMMANDS).map(([option, id]) => [id, option === 'filter_button' ? hasFilterButtons(t) : t[option as TableOption]]));
type SortMode = 'asc' | 'desc' | 'dialog';
type TabAction = 'rename' | 'duplicate' | 'delete' | 'hide' | 'left' | 'right' | 'show' | 'color';

const single = (p: Pos): Selection => ({ active: p, anchor: p, focus: p });
const fromRect = (r: Rect): Selection => ({ active: { r: r.r0, c: r.c0 }, anchor: { r: r.r0, c: r.c0 }, focus: { r: r.r1, c: r.c1 } });
const clamp = (n: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, n));
const BORDER = { s: 'thin', c: '#8590A3' } as const;

/**
 * Como Excel: al poner una letra más grande (un tamaño o un estilo como «Título»), las filas que se ven crecen para que
 * quepa; nunca se achican. Van en el mismo cambio que el formato (se deshacen juntos). Hasta 200 filas.
 */
function growRows(sheet: SheetMeta, list: Rect[], fs: number | null | undefined): Op[] {
  const size = fs ? rowHeightFor(fs, DEFAULT_ROW_HEIGHT) : null;
  if (!size || list.some((r) => r.r1 - r.r0 >= 200)) return [];
  const hidden = hiddenRowsOf(sheet);
  const wanted = [...new Set(list.flatMap((r) => Array.from({ length: r.r1 - r.r0 + 1 }, (_, i) => r.r0 + i)))].sort((x, y) => x - y);
  const ops: Op[] = [];
  for (const row of wanted) {
    if (filteredOut(hidden, row) || (sheet.row_heights[String(row)] ?? DEFAULT_ROW_HEIGHT) >= size) continue;
    const last = ops[ops.length - 1];
    if (last && last.end === row - 1) last.end = row;
    else ops.push({ type: 'resize', sheet: sheet.id, axis: 'row', start: row, end: row, size });
  }
  // Con muchas áreas separadas, las filas quedan como estaban (el lote no puede tener tantos cambios).
  return ops.length > 100 ? [] : ops;
}

/** Cómo se ve el formato antes de que responda el servidor, en todas las áreas (sin repetir celdas). */
function optimisticAreas(list: Rect[], patch: StylePatch, getCell: (r: number, c: number) => Cell | undefined): Cell[] | undefined {
  if (list.length === 1) return optimisticStyle(list[0]!, patch, getCell);
  if (list.reduce((n, x) => n + area(x), 0) > 5000) return undefined;
  const seen = new Set<string>();
  const out: Cell[] = [];
  for (const x of list) {
    for (const cell of optimisticStyle(x, patch, getCell) ?? []) {
      const k = key(cell.r, cell.c);
      if (!seen.has(k)) {
        seen.add(k);
        out.push(cell);
      }
    }
  }
  return out;
}

/** Ruta /sheets/:id. La clave reinicia el estado al abrir otro libro (deshacer, portapapeles y selección son de cada libro). */
export function WorkbookRoute() {
  const { id = '' } = useParams();
  return <WorkbookPage key={id} id={id} />;
}

function WorkbookPage({ id }: { id: string }) {
  const { t, lang, theme } = usePreferences();
  const s = t.sheets;
  const fnLang = lang === 'en' ? 'en' : 'es';
  const fns = useFunctions();
  const { can } = useAuth();
  const navigate = useNavigate();
  const wbs = useWorkbook(id);
  const { wb, sheets, send, ensure, isLoaded, loadedCells, epoch, version } = wbs;
  const cellOf = wbs.getCell;
  const readOnly = !can('data.write');
  // Hoja activa y su selección (la de cada hoja se recuerda al cambiar de pestaña).
  const [cur, setCur] = useState<{ sheet: string | null; sel: Selection }>({ sheet: null, sel: single({ r: 0, c: 0 }) });
  const [saved, setSaved] = useState<Record<string, Selection>>({});
  const [editing, setEditing] = useState<Editing>(null);
  const [zoom, setZoom] = useState(1);
  const [view, setView] = useState({ gridlines: true, headings: true, formulaBar: true, showFormulas: false, pageBreaks: false, outlineSymbols: true });
  const [painter, setPainter] = useState<{ sheet: string; rect: Rect } | null>(null);
  // Vista → Dividir ventana: la división de cada hoja (como en Excel, cada hoja tiene la suya; no se guarda en el libro).
  const [splits, setSplits] = useState<Record<string, SplitState>>({});
  const [dialog, setDialog] = useState<DialogState>(null);
  const [menu, setMenu] = useState<{ x: number; y: number; target: 'cell' | 'row' | 'col' | 'object' } | null>(null);
  const { toast, notify, dismiss: dismissToast } = useToast();
  // Buscar y reemplazar: panel abierto (y `key` cambia al volver a pedirlo) y lo último que se buscó.
  const [find, setFind] = useState<{ mode: FindMode; key: number } | null>(null);
  const [lastFind, setLastFind] = useState<FindMemory>(EMPTY_FIND);
  const [watching, setWatching] = useState(false); // Fórmulas → Ventana Inspección
  // «Rodear con un círculo datos no válidos»: las celdas marcadas de una hoja (y su tamaño al marcarlas).
  const [circles, setCircles] = useState<{ sheet: string; cells: [number, number][]; dims: string; revision: number } | null>(null);
  const appRef = useRef<HTMLDivElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);

  const errorText = (e: unknown) => (e instanceof ApiError ? ((s.errors as Record<string, string>)[e.code] ?? errorMessage(t, e)) : errorMessage(t, e));
  // Libros de antes del motor de cálculo o con funciones volátiles (HOY, AHORA…): se recalculan al abrirlos.
  const recalcScope = !readOnly ? wb?.needs_recalc : null;
  const wbId = wb?.id;
  useEffect(() => {
    if (wbId && recalcScope) void send([{ type: 'recalc', scope: recalcScope }]);
  }, [wbId, recalcScope, send]);

  const visible = useMemo(() => sheets.filter((x) => !x.hidden), [sheets]);
  // Si la hoja activa desaparece (se eliminó, se ocultó o se deshizo su creación), se muestra otra visible.
  const sheet: SheetMeta | undefined = sheets.find((x) => x.id === cur.sheet && !x.hidden) ?? visible[0];
  const sheetId = sheet?.id ?? '';
  const rows = sheet?.row_count ?? 1;
  const cols = sheet?.col_count ?? 1;
  // Los filtros de la hoja (el de Datos → Filtrar y el de cada tabla con botones) y las filas que ocultan entre todos.
  const filters = useMemo(() => filtersOf(sheet), [sheet]);
  const filtered = useMemo(() => filteredRowsOf(sheet), [sheet]);
  const selection = useMemo(() => {
    const raw = cur.sheet === sheetId ? cur.sel : saved[sheetId] ?? single({ r: 0, c: 0 });
    // La selección nunca queda fuera de la hoja (por ejemplo, después de eliminar filas).
    return clampSelection(raw, rows, cols);
  }, [cur, saved, sheetId, rows, cols]);
  const setSelection = useCallback((sel: Selection) => setCur({ sheet: sheetId, sel }), [sheetId]);

  const rect = useMemo(() => selRect(selection), [selection]);
  // Todas las áreas elegidas (con Ctrl+clic o «Ir a especial» puede haber varias; `rect` es la actual).
  const areas = useMemo(() => selAreas(selection), [selection]);
  const multi = areas.length > 1;
  const active = selection.active;
  // Vista de saltos de página: el área que se imprime y dónde empieza cada página (como en Excel).
  const [usedRange, setUsedRange] = useState<[number, number] | null>(null);
  const revisionNow = wb?.revision;
  // Formato condicional de lo que se ve (lo calcula el servidor; solo si la hoja tiene reglas).
  const condMarks = useCondMarks(id, sheetId, !!sheet?.cond_formats?.length, revisionNow, epoch);
  useEffect(() => {
    if (!view.pageBreaks || !sheetId) return;
    let alive = true;
    sheetsApi.cells(id, sheetId, { r0: 0, c0: 0, r1: 0, c1: 0 }).then((res) => alive && setUsedRange(res.used), () => undefined);
    return () => {
      alive = false;
    };
  }, [view.pageBreaks, id, sheetId, revisionNow]);
  const pageLines = useMemo(() => {
    if (!view.pageBreaks || !sheet) return null;
    const setup = fullSetup(sheet.page_setup);
    const area = printRange(setup, usedRange);
    if (!area) return null;
    const { width, height } = sizesOf(sheet, { col: 100, row: DEFAULT_ROW_HEIGHT });
    const { pages } = paginate(setup, area, width, height);
    return {
      area,
      rows: [...new Set(pages.map((p) => p.rows[0]))].filter((r) => r > area.r0),
      cols: [...new Set(pages.map((p) => p.cols[0]))].filter((c) => c > area.c0),
      manualRows: setup.row_breaks,
      manualCols: setup.col_breaks,
    };
  }, [view.pageBreaks, sheet, usedRange]);
  // Nombres definidos que valen en esta hoja (sugerencias al escribir y lista del cuadro de nombres).
  const names = useMemo(() => visibleNames(wb?.names ?? [], sheetId), [wb?.names, sheetId]);
  const getCell = useCallback((r: number, c: number) => cellOf(sheetId, r, c), [cellOf, sheetId]);
  const mergeAt = useCallback(
    (p: Pos): Rect | undefined => {
      for (const m of sheet?.merges ?? []) if (p.r >= m[0] && p.r <= m[2] && p.c >= m[1] && p.c <= m[3]) return { r0: m[0], c0: m[1], r1: m[2], c1: m[3] };
      return undefined;
    },
    [sheet],
  );
  const activeMerge = mergeAt(active);
  const target = activeMerge ? { r: activeMerge.r0, c: activeMerge.c0 } : active;
  const activeCell = sheet ? getCell(target.r, target.c) : undefined;
  // Con la ventana dividida, el panel activo.
  const gridEl = () =>
    boxRef.current?.querySelector<HTMLElement>('.rc-split__pane.is-active [role=grid]') ?? boxRef.current?.querySelector<HTMLElement>('[role=grid]') ?? null;
  // Dividir y las filas o columnas inmovilizadas no van juntas (como en Excel): inmovilizar quita la división.
  const frozen = !!sheet && (sheet.frozen_rows > 0 || sheet.frozen_cols > 0);
  const split = sheet && !frozen ? splits[sheet.id] ?? null : null;
  const setSplit = (sheetId: string, next: SplitState | null) =>
    setSplits((m) => {
      if (next) return { ...m, [sheetId]: next };
      if (!(sheetId in m)) return m;
      const rest = { ...m };
      delete rest[sheetId];
      return rest;
    });
  const toggleSplit = () => {
    if (!sheet) return;
    if (split) return setSplit(sheet.id, null);
    if (frozen) return notify(s.splitView.frozen);
    const el = gridEl();
    const box = boxRef.current?.querySelector<HTMLElement>('.rc-split');
    if (!el || !box) return;
    const { rows, cols } = axes(sheet, zoom);
    const b = box.getBoundingClientRect();
    const g = el.getBoundingClientRect();
    const next = splitAt({ left: cols.start(target.c), top: rows.start(target.r) }, { x: el.scrollLeft, y: el.scrollTop },
      { left: g.left - b.left, top: g.top - b.top, w: el.clientWidth, h: el.clientHeight });
    if (!next) return notify(s.splitView.noRoom);
    setSplit(sheet.id, next);
  };

  // El foco vuelve a la hoja en el siguiente cuadro (cuando ya se cerró lo que lo tenía). Si mientras tanto la persona
  // entró a otro campo de texto (el cuadro de nombres, la barra de fórmulas…), no se lo quita: lo que escriba va ahí.
  const focusGrid = () => {
    const from = document.activeElement;
    requestAnimationFrame(() => {
      const now = document.activeElement;
      if (now !== from && now instanceof HTMLElement && now.matches('input, textarea, select, [contenteditable="true"]')) return;
      gridEl()?.focus({ preventScroll: true });
    });
  };

  // ---- objetos de dibujo (imágenes, formas, cuadros de texto e íconos)

  // Gráficos: sus datos los lee el servidor cada vez que el libro cambia (solo si la hoja tiene gráficos).
  const cx = s.charts;
  const rawObjects = sheet?.objects;
  const hasCharts = useMemo(() => Array.isArray(rawObjects) && rawObjects.some((o) => (o as { kind?: string }).kind === 'chart'), [rawObjects]);
  // Si los gráficos piden más celdas de las que se leen de una vez, se avisa (se dibujan las primeras).
  const chartData = useChartData(id, sheetId, hasCharts, revisionNow, () => notify(cx.truncated));
  const chartText = useMemo<ChartText>(() => ({
    title: cx.title, increase: cx.increase, decrease: cx.decrease, total: cx.total, pivotEmpty: cx.pivotEmpty, pivotMissing: cx.pivotMissing,
    trend: (kind, series) => interpolate(cx.trendOf, { kind: (cx.trendNames as Record<string, string>)[kind] ?? kind, series }),
  }), [cx]);
  const fmtLocale = wb?.settings.locale ?? 'es-MX';
  const fmtDecimal = wb?.settings.decimal ?? '.';
  const chartCtx = useMemo<ChartCtx>(
    () => ({ data: chartData.charts, text: chartText, settings: { locale: fmtLocale, decimal: fmtDecimal } }),
    [chartData.charts, chartText, fmtLocale, fmtDecimal],
  );

  const dd = s.drawings;
  const drawLabels = useMemo<DrawingLabels>(() => ({
    base: (o) => (o.kind === 'shape' ? dd.shapes[(o.shape ?? 'rect') as ShapeName] ?? dd.shapes.rect : dd.base[o.kind]),
    kind: (o) => dd.kinds[o.kind],
    selected: (list) => interpolate(dd.selected, { names: list.join(', ') }),
    tooMany: dd.tooMany, needTwo: dd.needTwo, needGroup: dd.needGroup, drawHint: dd.drawHint, selectHint: dd.selectHint,
  }), [dd]);
  // Segmentaciones de datos: sus botones los arma el servidor; elegir filtra su tabla dinámica o su tabla.
  const slicers = useSlicers({
    workbookId: id, sheet, revision: revisionNow, target, readOnly, send: wbs.sendChecked, notify, describeError: errorText, focusGrid,
  });
  const drawings = useDrawings({
    workbookId: id, sheet, zoom, readOnly, active: target, send: wbs.sendChecked, notify, fail: (e) => notify(errorText(e)),
    onMenu: (x, y) => setMenu({ x, y, target: 'object' }), labels: drawLabels, chart: chartCtx, slicer: slicers.ctx,
  });
  const objectCommand = (action: ObjectAction) => {
    const dw = drawings;
    const any = () => {
      if (dw.chosen.length) return true;
      notify(dd.needObject);
      return false;
    };
    switch (action) {
      case 'image':
        pickImage((f) => void dw.insertImage(f).then(() => focusGrid()));
        return;
      case 'shapes':
      case 'icons':
        setDialog({ kind: action });
        return;
      case 'textBox':
        dw.ctl.setMode({ kind: 'draw', shape: 'rect', text: true });
        focusGrid();
        return;
      case 'select':
        dw.ctl.setMode(dw.ctl.mode?.kind === 'select' ? null : { kind: 'select' });
        focusGrid();
        return;
      case 'align':
        if (any()) dw.setPanel({ kind: 'format', focus: 'arrange' });
        return;
      case 'group':
        dw.group();
        return;
      case 'ungroup':
        dw.ungroup();
        return;
      case 'pane':
        dw.setPanel(dw.panel?.kind === 'selection' ? null : { kind: 'selection' });
        return;
      case 'format':
        if (any()) dw.setPanel({ kind: 'format' });
        return;
      case 'altText':
        if (any()) dw.setPanel({ kind: 'format', focus: 'alt' });
        return;
      case 'editText': {
        const one = dw.chosen.length === 1 ? dw.chosen[0]! : null;
        if (one && (one.kind === 'shape' || one.kind === 'text') && one.shape !== 'line' && one.shape !== 'arrow') dw.ctl.startEdit(one.id);
        else notify(dd.needObject);
        return;
      }
      case 'front':
      case 'forward':
      case 'backward':
      case 'back':
        if (any()) dw.order(action);
        return;
      case 'rotateRight':
      case 'rotateLeft':
        if (any()) dw.transform(action === 'rotateRight' ? 'right' : 'left');
        return;
      case 'flipV':
      case 'flipH':
        if (any()) dw.transform(action);
        return;
      case 'duplicate':
        if (any()) dw.duplicate();
        return;
      case 'delete':
        if (any()) {
          notify(interpolate(dd.deleted, { n: dw.chosen.length }));
          dw.remove(dw.chosen.map((o) => o.id));
        }
        return;
    }
  };

  // ---- gráficos (Insertar → Gráfico y Diseño de gráfico)

  /** La tabla dinámica de un gráfico dinámico y su hoja (null si ya no está). */
  const pivotHome = (pid: string): { sheet: string; p: Pivot } | null => {
    for (const x of sheets) {
      const p = pivotsOf(x).find((q) => q.id === pid);
      if (p) return { sheet: x.id, p };
    }
    return null;
  };
  const chosenChart = (): ChartDrawing | null => {
    const one = drawings.chosen.find((o): o is ChartDrawing => o.kind === 'chart');
    return one ?? null;
  };
  const chartCommand = (action: ChartAction) => {
    if (!sheet) return;
    if (action === 'insert') {
      if (readOnly) return;
      // Como Excel: con una sola celda elegida, el bloque de datos que la rodea; con un rango, ese rango.
      const one = rect.r0 === rect.r1 && rect.c0 === rect.c1;
      sheetsApi.region(id, sheet.id, rect, one).then((reg) => {
        if (reg.empty) {
          notify(cx.needData);
          return;
        }
        const [r0, c0, r1, c1] = reg.range;
        const block = { r0, c0, r1, c1 };
        const layout = guessLayout(block, reg.header, reg.kinds);
        const series = seriesFrom(sheet.name, block, layout, layout.by, 'column');
        if (!series.length) {
          notify(cx.needData);
          return;
        }
        const points = layout.by === 'col' ? r1 - r0 + 1 - (layout.headRow ? 1 : 0) : c1 - c0 + 1 - (layout.headCol ? 1 : 0);
        const xy = !layout.headCol && reg.kinds.length >= 2 && reg.kinds.every((k) => k === 'number');
        const rec = recommendCharts(series.length, points, xy)
          .map((r) => VARIANTS.find((v) => v.chart === r.chart && (v.grouping ?? 'clustered') === (r.grouping ?? 'clustered') && !v.combo)?.id)
          .filter((v): v is string => !!v);
        // El gráfico queda a la derecha de los datos (dos columnas después), con su esquina en la primera fila.
        const at = { r: r0, c: Math.min(c1 + 2, sheet.col_count - 1) };
        setDialog({ kind: 'chartInsert', block, layout, at, recommended: [...new Set(rec)] });
      }, (e: unknown) => notify(errorText(e)));
      return;
    }
    const chart = chosenChart();
    if (!chart) {
      notify(cx.needChart);
      return;
    }
    const home = chart.pivot ? pivotHome(chart.pivot) : null;
    if (chart.pivot && (action === 'selectData' || action === 'switchRowCol')) {
      // Los datos de un gráfico dinámico son los de su tabla dinámica: «Cambiar fila/columna» cambia sus campos de
      // filas por los de columnas (como Excel); «Seleccionar datos» dice dónde cambiarlos.
      if (!home) return notify(cx.pivotMissing);
      if (action === 'selectData') return notify(interpolate(cx.pivotData, { name: home.p.name }));
      if (readOnly) return;
      wbs.sendChecked([pivotPutOp(home.sheet, { ...home.p, rows: home.p.cols, cols: home.p.rows })])
        .then(() => notify(interpolate(cx.pivotSwitched, { name: home.p.name })), (e: unknown) => notify(errorText(e)));
      return;
    }
    switch (action) {
      case 'changeType':
      case 'selectData':
        setDialog({ kind: action === 'changeType' ? 'chartType' : 'chartData', id: chart.id });
        return;
      case 'switchRowCol':
        if (!chart.src) {
          notify(cx.noSource);
          return;
        }
        seriesForRange(id, sheets, chart.src, chart.by === 'col' ? 'row' : 'col', chart).then((res) => {
          if (res === 'bad' || res === 'empty') notify(res === 'bad' ? cx.noSource : cx.data.empty);
          else drawings.ctl.commit([{ ...chart, ...res }]);
        }, (e: unknown) => notify(errorText(e)));
        return;
      case 'elements':
      case 'colors':
        drawings.setPanel({ kind: 'format', focus: action });
        return;
      case 'saveImage': {
        const svg = boxRef.current?.querySelector<SVGSVGElement>(`[data-id="${chart.id}"] svg`);
        const name = `${chart.name}.png`;
        void chartImage(svg, chart.w, chart.h).then((blob) => {
          if (!blob) {
            notify(cx.imageError);
            return;
          }
          const url = URL.createObjectURL(blob);
          const a = document.createElement('a');
          a.href = url;
          a.download = name;
          a.click();
          setTimeout(() => URL.revokeObjectURL(url), 1000);
          notify(interpolate(cx.saved, { name }));
        });
        return;
      }
    }
  };
  /** Los gráficos del diálogo de tipos: al insertar, las series se arman de nuevo para cada tipo (en dispersión, la
   * primera columna de números es X); al cambiar el tipo, se conserva el gráfico. */
  const chartDialog = dialog?.kind === 'chartInsert' || dialog?.kind === 'chartType' || dialog?.kind === 'chartPivot' ? dialog : null;
  const typeChart = chartDialog?.kind === 'chartType' ? drawings.ctl.objects.find((o): o is ChartDrawing => o.id === chartDialog.id && o.kind === 'chart') : undefined;
  const dataChart = dialog?.kind === 'chartData' ? drawings.ctl.objects.find((o): o is ChartDrawing => o.id === dialog.id && o.kind === 'chart') : undefined;
  const sheetName = sheet?.name ?? '';
  const makeChart = useCallback((vid: string): ChartFields => {
    const v = variantById(vid) ?? VARIANTS[0]!;
    if (chartDialog?.kind === 'chartInsert') {
      const { block, layout } = chartDialog;
      const series = seriesFrom(sheetName, block, layout, layout.by, v.chart);
      return newChart(series, v, rangeRef(sheetName, block), layout.by);
    }
    if (chartDialog?.kind === 'chartPivot') return newPivotChart(chartDialog.pivot, v, chartDialog.slots);
    if (!typeChart) return newChart([], v, null, 'col');
    return vid === variantOf(typeChart) ? typeChart : withVariant(typeChart, v);
  }, [chartDialog, typeChart, sheetName]);

  // ---- escribir en celdas

  const moveAfter = useCallback(
    (sel: Selection, move: Move) => {
      if (move === 'none' || !sheet) return;
      if (sel.extra?.length) {
        // Con varias áreas, Enter y Tab recorren todas sus celdas, de un área a la siguiente (como Excel).
        const next = stepInAreas(sel, move === 'up' || move === 'left', move === 'left' || move === 'right');
        if (next) setSelection(next);
        return;
      }
      const ax = axes(sheet, 1);
      const r = selRect(sel);
      const m = mergeAt(sel.active);
      const isMergeOnly = !!m && m.r0 === r.r0 && m.c0 === r.c0 && m.r1 === r.r1 && m.c1 === r.c1;
      if (area(r) > 1 && !isMergeOnly) {
        // Dentro de un rango seleccionado, Enter y Tab recorren sus celdas sin perder la selección (como Excel).
        let { r: row, c: col } = sel.active;
        if (move === 'down' || move === 'up') {
          row += move === 'down' ? 1 : -1;
          if (row > r.r1) [row, col] = [r.r0, col + 1 > r.c1 ? r.c0 : col + 1];
          if (row < r.r0) [row, col] = [r.r1, col - 1 < r.c0 ? r.c1 : col - 1];
        } else {
          col += move === 'right' ? 1 : -1;
          if (col > r.c1) [row, col] = [row + 1 > r.r1 ? r.r0 : row + 1, r.c0];
          if (col < r.c0) [row, col] = [row - 1 < r.r0 ? r.r1 : row - 1, r.c1];
        }
        setSelection({ ...sel, active: { r: row, c: col } });
        return;
      }
      let { r: row, c: col } = sel.active;
      if (move === 'down') row = ax.rows.step(m ? m.r1 : row, 1);
      if (move === 'up') row = ax.rows.step(m ? m.r0 : row, -1);
      if (move === 'right') col = ax.cols.step(m ? m.c1 : col, 1);
      if (move === 'left') col = ax.cols.step(m ? m.c0 : col, -1);
      const next = mergeAt({ r: row, c: col });
      setSelection(next ? fromRect(next) : single({ r: row, c: col }));
    },
    [sheet, mergeAt, setSelection],
  );

  /** Escribir en una celda como al teclear: se ve al instante y el servidor revisa la validación de datos de la celda
   * (`check`). Si lo escrito no la cumple, no se guarda y aparece el mensaje de error de la regla (como en Excel). */
  const typeIn = useCallback(
    (sh: string, at: Pos, value: string, check: 'all' | 'stop') => {
      const prev = cellOf(sh, at.r, at.c);
      const cell: Cell = { r: at.r, c: at.c, i: value === '' ? null : value, v: null, s: prev?.s ?? null };
      const op: Op = { type: 'set_cells', sheet: sh, cells: [{ r: at.r, c: at.c, input: value }], check };
      void send([op], 'edit', { sheet: sh, cells: [cell] }, (e) => {
        if (!(e instanceof ApiError) || e.code !== 'validation.rejected') return false;
        const x = e.extra as { style?: ErrorStyle; title?: string | null; text?: string | null };
        setDialog({ kind: 'validationAlert', sheet: sh, r: at.r, c: at.c, value, style: x.style ?? 'stop', title: x.title ?? null, text: x.text ?? null });
        return true;
      });
    },
    [cellOf, send],
  );

  /** Ctrl+Enter: lo escrito va a todas las celdas elegidas (una fórmula se mueve en cada una como al copiarla). Se ve
   * al instante en la celda activa; las demás llegan con la respuesta. Si la validación lo rechaza, aparece su mensaje. */
  const enterAll = useCallback(
    (sh: string, ranges: number[][], at: Pos, value: string, check: 'all' | 'stop') => {
      const prev = cellOf(sh, at.r, at.c);
      const cell: Cell = { r: at.r, c: at.c, i: value === '' ? null : value, v: null, s: prev?.s ?? null };
      const op: Op = { type: 'enter_all', sheet: sh, ranges, at: [at.r, at.c], input: value, check };
      void send([op], 'edit', { sheet: sh, cells: [cell] }, (e) => {
        if (!(e instanceof ApiError) || e.code !== 'validation.rejected') return false;
        const x = e.extra as { style?: ErrorStyle; title?: string | null; text?: string | null };
        setDialog({ kind: 'validationAlert', sheet: sh, r: at.r, c: at.c, value, style: x.style ?? 'stop', title: x.title ?? null, text: x.text ?? null, all: ranges });
        return true;
      });
    },
    [cellOf, send],
  );

  const commit = useCallback(
    (move: Move) => {
      const ed = editing;
      if (!ed || !sheet) return;
      const sel = selection;
      const m = mergeAt(sel.active);
      const at = m ? { r: m.r0, c: m.c0 } : sel.active;
      const prev = cellOf(sheet.id, at.r, at.c);
      setEditing(null);
      if ((prev?.i ?? '') !== ed.value) typeIn(sheet.id, at, ed.value, 'all');
      moveAfter(sel, move);
    },
    [editing, sheet, selection, mergeAt, cellOf, typeIn, moveAfter],
  );

  const commitAll = useCallback(() => {
    const ed = editing;
    if (!ed || !sheet) return;
    const m = mergeAt(selection.active);
    // Con una sola celda (o una celda combinada), Ctrl+Enter guarda sin moverse, como Excel.
    if (!multi && (area(rect) === 1 || (m && area(m) === area(rect)))) return commit('none');
    setEditing(null);
    enterAll(sheet.id, areas.map(toList), m ? { r: m.r0, c: m.c0 } : selection.active, ed.value, 'all');
  }, [editing, sheet, selection, multi, rect, areas, mergeAt, commit, enterAll]);

  const applyStyle = useCallback(
    (patch: StylePatch) => {
      if (!sheet || readOnly) return;
      // Como Excel: con un filtro ocultando filas, el formato solo cambia lo que se ve.
      const spans = filteredRowsOf(sheet);
      const cells = optimisticAreas(areas, patch, (rr, cc) => cellOf(sheet.id, rr, cc))?.filter((x) => !filteredOut(spans, x.r));
      const op: Op = { type: 'style', sheet: sheet.id, ranges: areas.map(toList), patch, visible: true };
      void send([op, ...growRows(sheet, areas, patch.fs)], 'edit', cells && { sheet: sheet.id, cells });
    },
    [sheet, readOnly, areas, cellOf, send],
  );

  /** Inicio → Estilos de celda: el servidor cambia las partes que incluye el estilo (aquí se ve lo mismo antes). */
  const applyCellStyle = (name: string) => {
    const patch = cellStylePatch(name);
    if (!sheet || readOnly || !patch) return;
    setDialog(null);
    const spans = filteredRowsOf(sheet);
    const cells = optimisticAreas(areas, patch, (rr, cc) => cellOf(sheet.id, rr, cc))?.filter((x) => !filteredOut(spans, x.r));
    const op: Op = { type: 'cell_style', sheet: sheet.id, ranges: areas.map(toList), name, visible: true };
    void send([op, ...growRows(sheet, areas, patch.fs)], 'edit', cells && { sheet: sheet.id, cells });
  };

  // ---- hipervínculos (el vínculo va en el formato de la celda: se mueve con ella al ordenar, copiar o insertar)
  const activeLink = activeCell?.s?.lk;
  /** Insertar → Hipervínculo (Ctrl+K): con una celda (o la combinación activa) también se cambia el texto que muestra;
   * con varias, cada una conserva el suyo. Una fórmula conserva su resultado. */
  const openLink = () => {
    if (!sheet || !wb) return;
    const one = area(rect) === 1 || (!!activeMerge && activeMerge.r0 === rect.r0 && activeMerge.c0 === rect.c0 && activeMerge.r1 === rect.r1 && activeMerge.c1 === rect.c1);
    const shown = activeCell?.v ? formatValue(activeCell.v, activeCell.s?.nf, wb.settings) : activeCell?.i ?? '';
    const formula = one && !!activeCell?.i?.startsWith('=');
    const draft = draftFrom(activeLink, one && !formula ? shown : null, sheets, sheet, names);
    setDialog({ kind: 'link', sheet: sheet.id, rect, draft: formula ? { ...draft, formula: shown } : draft });
  };
  const saveLink = async (d: { sheet: string; rect: Rect }, link: CellLink, text: string | null) => {
    await wbs.sendChecked([{ type: 'link', sheet: d.sheet, ranges: [toList(d.rect)], link, ...(text !== null ? { text } : {}), visible: true }]);
  };
  const removeLink = (sh: string, r: Rect) => {
    if (readOnly) return;
    void send([{ type: 'link', sheet: sh, ranges: [toList(r)], link: null, visible: true }]).then(
      (res) => res && notify(interpolate(s.links.removed, { ref: rectLabel(r, rows, cols) })),
    );
  };
  /** Abre la página (en otra pestaña) o el correo, o va al lugar del libro. */
  const followLink = (link: CellLink | undefined) => {
    if (!link || !sheet) return;
    const href = safeHref(link);
    if (href && /^(https?|ftp):/i.test(href)) window.open(href, '_blank', 'noopener,noreferrer');
    else if (href) window.location.assign(href);
    else {
      const to = link.l ? placeTarget(link.l, sheets, names, sheet) : null;
      if (!to || to.sheet.hidden) return notify(s.links.broken);
      goToRange(to.sheet.id, toList(to.rect));
    }
  };
  const linkAt = (p: Pos): CellLink | undefined => {
    const m = mergeAt(p);
    return getCell(m ? m.r0 : p.r, m ? m.c0 : p.c)?.s?.lk;
  };

  const borders = (kind: BorderKind) => {
    if (!sheet || readOnly) return;
    const r = rect;
    const ops: Op[] = [];
    const style = (rr: Rect, patch: StylePatch) => ops.push({ type: 'style', sheet: sheet.id, ranges: [toList(rr)], patch, visible: true });
    if (kind === 'all') style(r, { bt: BORDER, bb: BORDER, bl: BORDER, br: BORDER });
    else if (kind === 'none') style(r, { bt: null, bb: null, bl: null, br: null });
    else if (kind === 'top') style({ ...r, r1: r.r0 }, { bt: BORDER });
    else if (kind === 'bottom') style({ ...r, r0: r.r1 }, { bb: BORDER });
    else {
      style({ ...r, r1: r.r0 }, { bt: BORDER });
      style({ ...r, r0: r.r1 }, { bb: BORDER });
      style({ ...r, c1: r.c0 }, { bl: BORDER });
      style({ ...r, c0: r.c1 }, { br: BORDER });
    }
    void send(ops);
  };

  const fill = (dir: 'down' | 'right') => {
    if (!sheet || readOnly) return;
    const r = rect;
    let src: Rect;
    let dst: Rect;
    if (dir === 'down') {
      if (r.r0 === r.r1) {
        if (r.r0 === 0) return;
        [src, dst] = [{ ...r, r0: r.r0 - 1, r1: r.r0 - 1 }, r];
      } else [src, dst] = [{ ...r, r1: r.r0 }, { ...r, r0: r.r0 + 1 }];
    } else if (r.c0 === r.c1) {
      if (r.c0 === 0) return;
      [src, dst] = [{ ...r, c0: r.c0 - 1, c1: r.c0 - 1 }, r];
    } else [src, dst] = [{ ...r, c1: r.c0 }, { ...r, c0: r.c0 + 1 }];
    if (area(dst) > MAX_COPY) return notify(s.errors['sheet.batch_too_large']);
    void send([{ type: 'copy', sheet: sheet.id, src_sheet: sheet.id, src: toList(src), dst: toList(dst), fill: true }]);
  };

  const applyPainter = (sel: Selection = selection) => {
    if (!painter || !sheet || readOnly) return;
    const dst = selRect(sel);
    void send([{ type: 'copy', sheet: sheet.id, src_sheet: painter.sheet, src: toList(painter.rect), dst: toList(dst), what: 'formats', fill: true }]);
    setPainter(null);
  };

  const autoFit = async (axis: 'row' | 'col', index: number) => {
    if (!sheet || !wb || readOnly) return;
    const r = rect;
    const whole = axis === 'col' ? r.r0 === 0 && r.r1 >= sheet.row_count - 1 : r.c0 === 0 && r.c1 >= sheet.col_count - 1;
    const [a, b] = axis === 'col' ? [r.c0, r.c1] : [r.r0, r.r1];
    const [from, to] = whole && index >= a && index <= b ? [a, b] : [index, index];
    if (to - from >= 200) return;
    const span = to - from + 1;
    const read: Rect = axis === 'col'
      ? { r0: 0, c0: from, r1: Math.min(sheet.row_count - 1, Math.floor(900_000 / span)), c1: to }
      : { r0: from, c0: 0, r1: to, c1: Math.min(sheet.col_count - 1, Math.floor(900_000 / span)) };
    const res = await sheetsApi.cells(id, sheet.id, read).catch(() => null);
    if (!res) return;
    const ax = axes(sheet, 1);
    const need = new Map<number, number>();
    for (const cell of res.cells) {
      const text = cell.v ? formatValue(cell.v, cell.s?.nf, wb.settings) : cell.i ?? '';
      if (!text) continue;
      const i = axis === 'col' ? cell.c : cell.r;
      const n = axis === 'col' ? neededWidth(text, cell.s) : neededHeight(text, cell.s, ax.cols.size(cell.c));
      need.set(i, Math.max(need.get(i) ?? 0, n));
    }
    const ops: Op[] = [];
    for (let i = from; i <= to; i++) {
      const n = need.get(i);
      const size = n === undefined ? null : axis === 'col' ? clamp(Math.ceil(n), 16, 2000) : Math.ceil(n) <= DEFAULT_ROW_HEIGHT ? null : clamp(Math.ceil(n), 4, 800);
      ops.push({ type: 'resize', sheet: sheet.id, axis, start: i, end: i, size });
    }
    if (ops.length) void send(ops);
  };

  const onResize = (axis: 'row' | 'col', index: number, size: number) => {
    if (!sheet || readOnly) return;
    const r = rect;
    const whole = axis === 'col' ? r.r0 === 0 && r.r1 >= sheet.row_count - 1 : r.c0 === 0 && r.c1 >= sheet.col_count - 1;
    const [a, b] = axis === 'col' ? [r.c0, r.c1] : [r.r0, r.r1];
    const [start, end] = whole && index >= a && index <= b ? [a, b] : [index, index];
    void send([{ type: 'resize', sheet: sheet.id, axis, start, end, size: axis === 'col' ? clamp(size, 16, 2000) : clamp(size, 4, 800) }]);
  };

  // ---- hojas, selección y vista

  // ---- Vista → Vistas personalizadas
  // La primera celda que se ve (sin contar lo inmovilizado) de la hoja que está a la vista, y la de las otras hojas
  // cuando se dejaron.
  const [tops, setTops] = useState<Record<string, [number, number]>>({});
  const firstShown = (sh: SheetMeta): [number, number] => {
    const el = gridEl();
    if (!el) return [0, 0];
    const { rows: ry, cols: cx } = axes(sh, zoom);
    const fr = Math.min(sh.frozen_rows, sh.row_count);
    const fc = Math.min(sh.frozen_cols, sh.col_count);
    return [ry.at(el.scrollTop + ry.start(fr)), cx.at(el.scrollLeft + cx.start(fc))];
  };
  const addView = async (name: string, print: boolean, hidden: boolean): Promise<string | null> => {
    if (!sheet) return null;
    const cells = sheets.map((sh) => {
      const sel: Selection | undefined = sh.id === sheet.id ? selection : saved[sh.id];
      const r = sel ? selRect(sel) : { r0: 0, c0: 0, r1: 0, c1: 0 };
      return {
        sheet: sh.id, active: sel ? [sel.active.r, sel.active.c] : [0, 0], sel: [r.r0, r.c0, r.r1, r.c1],
        top: sh.id === sheet.id ? firstShown(sh) : tops[sh.id] ?? [0, 0],
      };
    });
    try {
      await wbs.sendChecked([{
        type: 'view_add', name, sheet: sheet.id, zoom, gridlines: view.gridlines, headings: view.headings, formulas: view.showFormulas,
        print, hidden, cells,
      }]);
    } catch (e) {
      return errorText(e);
    }
    closeDialog();
    notify(interpolate(s.customViews.added, { name }));
    return null;
  };
  const removeView = async (name: string): Promise<string | null> => {
    try {
      await wbs.sendChecked([{ type: 'view_delete', name }]);
    } catch (e) {
      return errorText(e);
    }
    notify(interpolate(s.customViews.removed, { name }));
    return null;
  };
  /** Mostrar una vista: el servidor pone cada hoja como estaba (inmovilizar, filas y columnas ocultas, filtro,
   * impresión) y aquí vuelven la hoja activa, el zoom, lo que se muestra, la selección de cada hoja y lo que se veía. */
  const showView = async (name: string): Promise<string | null> => {
    if (editing) commit('none');
    let res: OpsResult;
    try {
      res = await wbs.sendChecked([{ type: 'view_show', name }]);
    } catch (e) {
      return errorText(e);
    }
    closeDialog();
    const info = res.info?.view;
    const stored = info && (res.views ?? wb?.views ?? []).find((v) => viewKey(v.name) === viewKey(info.name));
    if (!info || !stored) return null;
    const nextZoom = clamp(info.zoom, 0.5, 2);
    setZoom(nextZoom);
    setView((v) => ({ ...v, gridlines: info.gridlines, headings: info.headings, showFormulas: info.formulas }));
    setSplits({});
    const live = new Map(res.sheets.map((x) => [x.id, x]));
    const picked: Record<string, Selection> = {};
    const shownAt: Record<string, [number, number]> = {};
    for (const sv of stored.sheets) {
      const sh = live.get(sv.sheet);
      if (!sh) continue;
      const [r0, c0, r1, c1] = sv.sel;
      picked[sv.sheet] = clampSelection(fromAreas([{ r0, c0, r1, c1 }], { r: sv.active[0], c: sv.active[1] }), sh.row_count, sh.col_count);
      shownAt[sv.sheet] = sv.top;
    }
    const target = live.get(info.sheet);
    const to = target && !target.hidden ? target : sheet;
    if (!to) return null;
    setSaved((m) => ({ ...m, ...picked }));
    setTops((m) => ({ ...m, ...shownAt }));
    setCur({ sheet: to.id, sel: picked[to.id] ?? (to.id === sheet?.id ? selection : single({ r: 0, c: 0 })) });
    notify(to.id === info.sheet ? interpolate(s.customViews.shown, { name: info.name }) : s.customViews.missingSheet);
    // Lo que se veía: cuando la hoja ya está dibujada con el zoom de la vista (después de seguir a la celda activa).
    const top = stored.sheets.find((x) => x.sheet === to.id)?.top;
    const meta = live.get(to.id) ?? to;
    requestAnimationFrame(() => requestAnimationFrame(() => {
      const el = gridEl();
      if (!el || !top) return;
      const { rows: ry, cols: cx } = axes(meta, nextZoom);
      const fr = Math.min(meta.frozen_rows, meta.row_count);
      const fc = Math.min(meta.frozen_cols, meta.col_count);
      el.scrollTo({ top: Math.max(0, ry.start(Math.min(top[0], meta.row_count - 1)) - ry.start(fr)), left: Math.max(0, cx.start(Math.min(top[1], meta.col_count - 1)) - cx.start(fc)) });
      el.focus({ preventScroll: true });
    }));
    return null;
  };

  const switchSheet = (to: string, sel?: Selection) => {
    if (editing) commit('none');
    if (sheet) {
      setSaved((m) => ({ ...m, [sheet.id]: selection }));
      const top = firstShown(sheet);
      setTops((m) => ({ ...m, [sheet.id]: top }));
    }
    setCur({ sheet: to, sel: sel ?? saved[to] ?? single({ r: 0, c: 0 }) });
    focusGrid();
  };

  /** «Ir a» y el cuadro de nombres: una dirección, un rango o un nombre definido. Con `define`, un nombre nuevo
   * escrito en el cuadro de nombres se define para la selección (como en Excel). */
  const selectRange = (text: string, define = false): boolean => {
    const typed = text.trim();
    const named = sheet && wb ? findName(wb.names, typed, sheet.id) : undefined;
    if (named) {
      const to = nameTarget(named, sheets);
      if (!to || to.sheet.hidden) return false;
      if (drawings.chosen.length) drawings.ctl.select([]); // ir a celdas deja de elegir los objetos (como Excel)
      goToRange(to.sheet.id, toList(to.rect));
      return true;
    }
    if (define && sheet && !readOnly && !typed.includes('!') && isValidName(typed) && !parseRange(typed, sheet.row_count, sheet.col_count)) {
      const formula = selectionRef(sheet.name, rect);
      void send([{ type: 'name_put', name: typed, formula, home: sheet.id }]).then(
        (res) => res && notify(interpolate(s.nameDefined, { name: typed, ref: formula.slice(1) })),
      );
      focusGrid();
      return true;
    }
    let dest = sheet;
    let ref = typed;
    const bang = ref.lastIndexOf('!');
    if (bang > 0) {
      const name = ref.slice(0, bang).replace(/^'(.*)'$/, '$1').toLowerCase();
      dest = sheets.find((x) => x.name.toLowerCase() === name && !x.hidden);
      ref = ref.slice(bang + 1);
    }
    if (!dest) return false;
    const r = parseRange(ref, dest.row_count, dest.col_count);
    if (!r || r.r1 >= dest.row_count || r.c1 >= dest.col_count) return false;
    if (drawings.chosen.length) drawings.ctl.select([]);
    if (dest.id !== sheet?.id) switchSheet(dest.id, fromRect(r));
    else {
      setSelection(fromRect(r));
      focusGrid();
    }
    return true;
  };

  const addSheet = () => void send([{ type: 'sheet_add' }]).then((res) => res?.new_sheet && switchSheet(res.new_sheet));

  const onTabAction = (action: TabAction, sh: SheetMeta, color?: string | null) => {
    if (readOnly) return;
    if (action === 'rename') {
      setDialog({ kind: 'prompt', label: s.sheetRenamePrompt, initial: sh.name, onOk: (v) => {
        const name = v.trim();
        if (name && name !== sh.name) void send([{ type: 'sheet_rename', sheet: sh.id, name }]);
      } });
    } else if (action === 'duplicate') void send([{ type: 'sheet_duplicate', sheet: sh.id }]).then((res) => res?.new_sheet && switchSheet(res.new_sheet));
    else if (action === 'delete') setDialog({ kind: 'confirm', message: interpolate(s.deleteSheetConfirm, { name: sh.name }), onOk: () => void send([{ type: 'sheet_delete', sheet: sh.id }]) });
    else if (action === 'hide') void send([{ type: 'sheet_update', sheet: sh.id, hidden: true }]);
    else if (action === 'show') void send([{ type: 'sheet_update', sheet: sh.id, hidden: false }]).then((res) => res && switchSheet(sh.id));
    else if (action === 'color') void send([{ type: 'sheet_update', sheet: sh.id, color: color ?? null }]);
    else {
      // Mover a la izquierda o a la derecha, saltando las hojas ocultas.
      const i = sheets.findIndex((x) => x.id === sh.id);
      let j = i;
      do j += action === 'left' ? -1 : 1;
      while (j >= 0 && j < sheets.length && sheets[j]?.hidden);
      if (j >= 0 && j < sheets.length) void send([{ type: 'sheet_move', sheet: sh.id, position: j }]);
    }
  };

  const zoomToSelection = () => {
    const el = boxRef.current;
    if (!el || !sheet) return;
    const ax = axes(sheet, 1);
    const w = ax.cols.start(rect.c1 + 1) - ax.cols.start(rect.c0);
    const h = ax.rows.start(rect.r1 + 1) - ax.rows.start(rect.r0);
    const z = Math.min((el.clientWidth - 64) / Math.max(1, w), (el.clientHeight - 40) / Math.max(1, h));
    setZoom(clamp(Math.round(z * 20) / 20, 0.5, 2));
  };

  const fullscreen = () => {
    if (document.fullscreenElement) void document.exitFullscreen();
    else if (document.fullscreenEnabled && appRef.current?.requestFullscreen) void appRef.current.requestFullscreen().catch(() => notify(s.fullscreenUnavailable));
    else notify(s.fullscreenUnavailable);
  };

  const fail = (e: unknown) => notify(errorText(e));
  const workbook = {
    create: () => void sheetsApi.create(s.untitled).then((w) => navigate(`/sheets/${w.id}`), fail),
    rename: () => wb && setDialog({ kind: 'prompt', label: s.renamePrompt, initial: wb.name, onOk: (v) => {
      const name = v.trim();
      if (name && name !== wb.name) void sheetsApi.update(id, { name }).then((res) => wbs.setWb((p) => p && { ...p, name: res.name, updated_at: res.updated_at }), fail);
    } }),
    duplicate: (open: boolean) => void sheetsApi.duplicate(id).then((w) => (open ? navigate(`/sheets/${w.id}`) : notify(interpolate(s.copyCreated, { name: w.name }))), fail),
    trash: () => void sheetsApi.trash(id).then(() => navigate('/sheets'), fail),
    save: () => notify(wbs.pending() > 0 ? s.saving : s.autosaved),
  };

  const saveSettings = (next: Partial<WorkbookSettings>) =>
    void sheetsApi.update(id, { settings: next }).then((res) => wbs.setWb((p) => p && { ...p, settings: res.settings }), fail);

  // ---- portapapeles

  const clipboard = useClipboard({
    workbookId: id, sheet, rect, multi, settings: wb?.settings, readOnly, isLoaded, getCell: cellOf, send,
    select: (r) => setSelection(fromRect(r)), notify,
    msg: {
      copyTooLarge: s.copyTooLarge, loadingSelection: s.loadingSelection, clipboardWriteBlocked: s.clipboardWriteBlocked, clipboardBlocked: s.clipboardBlocked,
      pasteNeedsCopy: s.pasteNeedsCopy, tooMany: s.errors['sheet.batch_too_large'], cutSpecial: s.errors['sheet.cut_special'],
      multiSelection: s.multiSelection,
    },
  });

  // ---- comandos de menús, barra de herramientas, menú contextual y teclado

  // ---- fórmulas

  const autosum = () => {
    if (!sheet || readOnly) return;
    const sum = fnLang === 'es' ? 'SUMA' : 'SUM';
    const r = rect;
    const onlyMerge = !!activeMerge && area(activeMerge) === area(r) && activeMerge.r0 === r.r0 && activeMerge.c0 === r.c0;
    if (area(r) > 1 && !onlyMerge) {
      void sumSelection(sheet, r, sum);
      return;
    }
    const found = autosumRange((rr, cc) => getCell(rr, cc)?.v?.t === 'n', target.r, target.c);
    setEditing({ value: `=${sum}(${found ? `${a1(found[0], found[1])}:${a1(found[2], found[3])}` : ''})`, mode: 'edit', source: 'cell' });
  };

  /**
   * Autosuma con un rango seleccionado, como Excel: una SUMA por columna (o una sola, a la derecha, si la selección es
   * de una fila). Va en la última fila (o columna) de la selección si está vacía y, si no, en la primera vacía después;
   * nunca escribe encima de datos.
   */
  const sumSelection = async (sh: SheetMeta, r: Rect, sum: string) => {
    const across = r.r0 === r.r1;
    const last = across ? r.c1 : r.r1;
    const limit = Math.min(last + 20, (across ? sh.col_count : sh.row_count) - 1);
    await ensure(sh.id, across ? { r0: r.r0, c0: last, r1: r.r0, c1: limit } : { r0: last, c0: r.c0, r1: limit, c1: r.c1 });
    const free = (k: number) => (across ? !cellOf(sh.id, r.r0, k)?.i
      : Array.from({ length: r.c1 - r.c0 + 1 }, (_, i) => r.c0 + i).every((c) => !cellOf(sh.id, k, c)?.i));
    let at = free(last) ? last : -1;
    for (let k = last + 1; at < 0 && k <= limit; k++) if (free(k)) at = k;
    if (at < 0) return notify(s.autosumNoRoom);
    const end = at === last ? last - 1 : last;
    const cells = across
      ? [{ r: r.r0, c: at, input: `=${sum}(${a1(r.r0, r.c0)}:${a1(r.r0, end)})` }]
      : Array.from({ length: r.c1 - r.c0 + 1 }, (_, i) => ({ r: at, c: r.c0 + i, input: `=${sum}(${a1(r.r0, r.c0 + i)}:${a1(end, r.c0 + i)})` }));
    void send([{ type: 'set_cells', sheet: sh.id, cells }]);
  };

  const refStyle = (kind: 'absolute' | 'relative' | 'mixed') => {
    if (!sheet || readOnly) return;
    const raw = activeCell?.i;
    if (!raw?.startsWith('=')) return notify(s.notAFormula);
    const next = setAllRefs(raw, kind);
    if (next !== raw) void send([{ type: 'set_cells', sheet: sheet.id, cells: [{ r: target.r, c: target.c, input: next }] }]);
  };

  const calc = (kind: 'now' | 'auto' | 'manual') => {
    if (readOnly) return;
    if (kind === 'now') {
      void send([{ type: 'recalc', scope: 'all' }]).then((res) => res && notify(s.calcDone));
      return;
    }
    void sheetsApi.update(id, { settings: { calc: kind } }).then((res) => {
      wbs.setWb((p) => p && { ...p, settings: res.settings });
      notify(kind === 'manual' ? s.calcManualOn : s.calcAutoOn);
    }, fail);
  };

  /** Insertar → Símbolo: va al final de lo que se escribe en la celda o, si no se está escribiendo, al final de lo que
   * tiene la celda activa (se guarda enseguida; se deshace con Ctrl+Z). */
  const insertSymbol = (ch: string) => {
    if (readOnly || !sheet) return;
    if (editing) return setEditing({ ...editing, value: editing.value + ch });
    const at = { r: target.r, c: target.c };
    const now = cellOf(sheet.id, at.r, at.c)?.i ?? '';
    void send([{ type: 'set_cells', sheet: sheet.id, cells: [{ ...at, input: now + ch }] }]);
  };

  // ---- Insertar → Casilla (la celda se ve como casilla: VERDADERO marcada, FALSO o vacía sin marcar)
  const boolWord = (on: boolean) => (wb?.settings.locale.startsWith('es') ? (on ? 'VERDADERO' : 'FALSO') : on ? 'TRUE' : 'FALSE');
  const isCheckbox = (sh: SheetMeta, r: number, c: number) => {
    const cell = cellOf(sh.id, r, c);
    return !!cell?.s?.cb && (!cell.v || cell.v.t === 'b') && !cell.i?.startsWith('=');
  };
  /** Las celdas elegidas se vuelven casillas; las vacías (de lo que ya se cargó) quedan en FALSO, como en Excel. */
  const insertCheckboxes = () => {
    if (!sheet || readOnly) return;
    const blanks: { r: number; c: number; input: string }[] = [];
    for (const a of areas) {
      if (area(a) > 5000 || !wbs.isLoaded(sheet.id, a)) continue;
      for (let r = a.r0; r <= a.r1; r++) {
        for (let c = a.c0; c <= a.c1; c++) if (!cellOf(sheet.id, r, c)?.i) blanks.push({ r, c, input: boolWord(false) });
      }
    }
    const style: Op = { type: 'style', sheet: sheet.id, ranges: areas.map(toList), patch: { cb: true }, visible: true };
    const cells = optimisticAreas(areas, { cb: true }, (rr, cc) => cellOf(sheet.id, rr, cc));
    void send([style, ...(blanks.length ? [{ type: 'set_cells', sheet: sheet.id, cells: blanks }] : [])], 'edit', cells && { sheet: sheet.id, cells });
  };
  /** Marcar o desmarcar: con varias casillas elegidas, si alguna está sin marcar se marcan todas (como en Excel). */
  const toggleChecks = (at?: { r: number; c: number }) => {
    if (!sheet || readOnly) return false;
    const list: { r: number; c: number }[] = [];
    if (at) list.push(at);
    else {
      for (const a of areas) {
        if (area(a) > 5000) continue;
        for (let r = a.r0; r <= a.r1; r++) for (let c = a.c0; c <= a.c1; c++) if (isCheckbox(sheet, r, c)) list.push({ r, c });
      }
    }
    const boxes = list.filter((x) => isCheckbox(sheet, x.r, x.c));
    if (!boxes.length) return false;
    const on = boxes.some((x) => !(cellOf(sheet.id, x.r, x.c)?.v?.v === true));
    void send([{ type: 'set_cells', sheet: sheet.id, cells: boxes.map((x) => ({ r: x.r, c: x.c, input: boolWord(on) })) }]);
    return true;
  };

  /** Insertar → Imagen en celda: la imagen queda dentro de la celda activa (se ajusta a ella sin deformarse). */
  const imageInCell = () => {
    if (!sheet || readOnly) return;
    const at = { r: target.r, c: target.c };
    const sh = sheet.id;
    pickImage((file) => {
      sheetsApi.uploadImage(id, file).then((img) => {
        const alt = file.name.replace(/\.[^.]+$/, '').slice(0, 200);
        const patch: StylePatch = { im: { id: img.id, alt } };
        void send([{ type: 'style', sheet: sh, ranges: [[at.r, at.c, at.r, at.c]], patch, visible: true }]);
        focusGrid();
      }, fail);
    });
  };

  const insertFunction = (f: FunctionInfo) => {
    setDialog(null);
    rememberFunction(f.name);
    if (readOnly || !sheet) return;
    setEditing({ value: `=${fnLang === 'es' ? f.es : f.name}(`, mode: 'edit', source: 'cell' });
  };

  const goToRange = (sheetTo: string, range: [number, number, number, number]) => {
    setDialog(null);
    const r = { r0: range[0], c0: range[1], r1: range[2], c1: range[3] };
    if (sheetTo !== sheet?.id) switchSheet(sheetTo, fromRect(r));
    else {
      setSelection(fromRect(r));
      focusGrid();
    }
  };

  /** Buscar: lleva la selección a la celda encontrada sin cerrar el panel ni quitarle el foco. */
  const revealCell = (sheetTo: string, r: number, c: number) => {
    if (editing) commit('none');
    const sel = single({ r, c });
    if (sheetTo !== sheet?.id) {
      if (sheet) setSaved((m) => ({ ...m, [sheet.id]: selection }));
      setCur({ sheet: sheetTo, sel });
    } else setSelection(sel);
  };
  const openFind = (mode: FindMode) => setFind((f) => ({ mode: readOnly ? 'find' : mode, key: (f?.key ?? 0) + 1 }));

  // ---- ordenar (como Excel: con una celda se ordena el bloque de datos que la rodea; con un rango, ese rango)

  const sortedText = (res: { info?: { moved?: number } }, spec: Pick<SortSpec, 'range' | 'header' | 'orientation'>) => {
    if (!res.info?.moved) return s.sortDialog.already;
    const r = spec.header && spec.orientation === 'rows' ? { ...spec.range, r0: spec.range.r0 + 1 } : spec.range;
    return interpolate(s.sortDialog.sorted, { ref: rectLabel(r, rows, cols) });
  };
  /** Ordenar de A a Z / de Z a A por la columna de la celda activa, o abrir el diálogo con ese rango ya marcado. */
  const runSort = (mode: SortMode, sheetTo: string, region: SortRegion, select: boolean) => {
    if (region.empty) return notify(s.sortDialog.nothing);
    const range = rectOf(region.range);
    // La celda activa se queda donde estaba (dentro del rango que se ordena), como en Excel.
    const at = contains(range, target.r, target.c) ? target : { r: range.r0, c: range.c0 };
    if (select) setSelection({ active: at, anchor: { r: range.r0, c: range.c0 }, focus: { r: range.r1, c: range.c1 } });
    if (mode === 'dialog') {
      setDialog({ kind: 'sort', sheet: sheetTo, region });
      return;
    }
    const spec: SortSpec = {
      range, header: region.header, orientation: 'rows', caseSensitive: false,
      levels: [{ index: at.c, by: 'values', descending: mode === 'desc', color: null, order: null }],
    };
    wbs.sendChecked([sortOp(sheetTo, spec)]).then((res) => notify(sortedText(res, spec)), fail);
  };
  const sort = async (mode: SortMode) => {
    if (!sheet || readOnly) return;
    const sh = sheet.id;
    const sel = rect;
    const one = area(sel) === 1 || (!!activeMerge && area(activeMerge) === area(sel) && activeMerge.r0 === sel.r0 && activeMerge.c0 === sel.c0);
    try {
      const wide = await sheetsApi.region(id, sh, one ? { r0: target.r, c0: target.c, r1: target.r, c1: target.c } : sel, true);
      if (one) return runSort(mode, sh, wide, mode === 'dialog');
      // Hay datos junto a la selección: se pregunta si ampliarla (si no, esas columnas quedarían desalineadas).
      if (!wide.empty && dataBeside(sel, rectOf(wide.range))) return setDialog({ kind: 'sortWarning', sheet: sh, mode, sel, wide });
      runSort(mode, sh, await sheetsApi.region(id, sh, sel, false), false);
    } catch (e) {
      fail(e);
    }
  };
  const chooseSortRange = async (d: { sheet: string; mode: SortMode; sel: Rect; wide: SortRegion }, expand: boolean) => {
    setDialog(null);
    focusGrid();
    try {
      runSort(d.mode, d.sheet, expand ? d.wide : await sheetsApi.region(id, d.sheet, d.sel, false), expand);
    } catch (e) {
      fail(e);
    }
  };

  // ---- filtro (Datos → Filtrar; como Excel, uno por hoja y el de cada tabla con botones de filtro)

  /** Título de una columna del filtro (o «Columna B» si está vacío). */
  const filterName = (f: AutoFilter, col: number) => {
    const cell = getCell(f.range[0], col);
    const text = cell?.v && wb ? formatValue(cell.v, cell.s?.nf, wb.settings) : cell?.i ?? '';
    return text.trim() || `${s.sortDialog.column} ${colLetters(col)}`;
  };
  /** El filtro de la hoja (`table` null) o el de esa tabla, si todavía tiene botones. */
  const filterBy = (table: string | null) => filters.find((x) => (x.table?.id ?? null) === table);
  /** Abre la ventana de filtro de una columna junto a su botón (antes trae sus valores del servidor). */
  const openFilterMenu = async (table: string | null, col: number, box: DOMRect) => {
    if (!sheet || readOnly) return;
    const found = filterBy(table);
    if (!found) return;
    if (editing) commit('none');
    const sh = sheet.id;
    try {
      const values = await sheetsApi.filterValues(id, sh, col, table ?? undefined);
      const w = 360;
      // Debajo del título de la columna y alineada a su borde izquierdo (sin salirse de la pantalla).
      const anchor = { x: clamp(box.left, 16, Math.max(16, window.innerWidth - w - 16)), y: clamp(box.bottom + 2, 16, Math.max(16, window.innerHeight - 460)) };
      setDialog({ kind: 'filter', sheet: sh, table, col, name: filterName(found.filter, col), values, anchor });
    } catch (e) {
      fail(e);
    }
  };
  /** Filtrar (activar o quitar), Borrar (los criterios) y Volver a aplicar. Como Excel, con la celda activa en una tabla
   * son de la tabla: Filtrar pone o quita sus botones de filtro. */
  const filterCommand = (action: 'toggle' | 'clear' | 'reapply') => {
    if (!sheet || readOnly) return;
    const sh = sheet.id;
    const table = tableAt(tablesOf(sheet), target.r, target.c);
    if (table) return tableFilterCommand(sh, table, action);
    const f = filterOf(sheet);
    if (action !== 'toggle' && !f) return notify(s.filterMenu.noFilter);
    // Con un filtro avanzado, Filtrar pone el automático (con botones) en su lugar; Borrar lo quita (como Excel).
    const op = action === 'toggle' ? filterToggleOp(sh, f && !f.advanced ? null : rect) : filterApplyOp(sh, action === 'clear');
    wbs.sendChecked([op]).then((res) => {
      const now = filterOf(res.sheets.find((x) => x.id === sh));
      if (action === 'clear') notify(f?.advanced ? s.filterMenu.advancedCleared : s.filterMenu.cleared);
      else if (action === 'reapply') notify(now ? interpolate(s.filterMenu.reapplied, filterCounts(now)) : s.filterMenu.noFilter);
      else notify(now ? interpolate(s.filterMenu.on, { ref: rectLabel(filterRect(now), rows, cols) }) : s.filterMenu.off);
    }, fail);
  };
  const tableFilterCommand = (sh: string, table: Table, action: 'toggle' | 'clear' | 'reapply') => {
    if (action === 'toggle') return setTableOption(sh, table, 'filter_button');
    if (!hasFilterButtons(table)) return notify(interpolate(s.filterMenu.tableNoFilter, { name: table.name }));
    wbs.sendChecked([filterApplyOp(sh, action === 'clear', table.id)]).then((res) => {
      const now = res.sheets.find((x) => x.id === sh)?.tables?.find((x) => x.id === table.id);
      const f = now && tableFilterOf(now);
      if (action === 'clear') notify(s.filterMenu.cleared);
      else notify(f ? interpolate(s.filterMenu.reapplied, filterCounts(f)) : interpolate(s.filterMenu.tableNoFilter, { name: table.name }));
    }, fail);
  };
  /** Ordenar desde el botón de una columna: el rango del filtro sin la fila de títulos (en una tabla, sus filas de
   * datos, sin la de totales). */
  const filterSort = async (sheetTo: string, f: AutoFilter, col: number, descending: boolean) => {
    const spec: SortSpec = {
      range: filterRect(f), header: true, orientation: 'rows', caseSensitive: false,
      levels: [{ index: col, by: 'values', descending, color: null, order: null }],
    };
    const res = await wbs.sendChecked([sortOp(sheetTo, spec)]);
    notify(sortedText(res, spec));
  };
  /** Datos → Filtro avanzado: la lista es el filtro avanzado que ya hay o la región de datos de la celda activa (o la
   * selección), y los criterios, los que ya tenía. */
  const openAdvanced = async () => {
    if (!sheet || readOnly) return;
    if (editing) commit('none');
    const sh = sheet.id;
    const f = filterOf(sheet);
    const spec = f?.advanced;
    try {
      let list = f && spec ? filterRect(f) : rect;
      if (!spec) {
        const one = rect.r0 === rect.r1 && rect.c0 === rect.c1;
        const whole = (rect.r0 === 0 && rect.r1 >= rows - 1) || (rect.c0 === 0 && rect.c1 >= cols - 1);
        const region = one || whole ? await sheetsApi.region(id, sh, rect, one) : null;
        if (region && !region.empty) list = rectOf(region.range);
      }
      const criteria = spec?.criteria ? sheetRangeText({ sheet: spec.criteria_sheet ?? sh, rect: rectOf(spec.criteria) }, sheets, sh) : '';
      setDialog({ kind: 'advanced', sheet: sh, list: sheetRangeText({ sheet: sh, rect: list }, sheets, sh), criteria, unique: !!spec?.unique });
    } catch (e) {
      fail(e);
    }
  };
  const saveAdvanced = async (q: AdvancedRequest) => {
    const res = await wbs.sendChecked([advancedFilterOp(q)]);
    const info = res.info?.advanced;
    if (!info) return;
    if (q.action === 'copy' && info.range) {
      const out = rectOf(info.range);
      setSelection({ active: { r: out.r0, c: out.c0 }, anchor: { r: out.r0, c: out.c0 }, focus: { r: out.r1, c: out.c1 } });
      notify(interpolate(s.advanced.copied, { shown: info.shown, total: info.total, ref: rectLabel(out, rows, cols) }));
    } else notify(interpolate(s.advanced.filtered, { shown: info.shown, total: info.total }));
  };
  /** «X de Y registros» en la barra de estado: el filtro de la celda activa si filtra; si no, el primero que filtra. */
  const countedFilter = filters.find((x) => isFiltering(x.filter) && contains(x.table ? tableRect(x.table) : filterRect(x.filter), target.r, target.c))
    ?? filters.find((x) => isFiltering(x.filter));
  const dialogFilter = dialog?.kind === 'filter' && dialog.sheet === sheetId ? filterBy(dialog.table) : undefined;

  // ---- validación de datos (Datos → Validación de datos; como Excel, una regla por celda y el servidor revisa lo escrito)

  const vt = s.validation;
  const activeRule = sheet ? ruleAt(rulesOf(sheet), target.r, target.c) : undefined;
  /** Una selección de columnas (o filas) completas vale para la columna entera, también para las filas que se agreguen. */
  const wholeRect = (r: Rect): Rect => ({
    ...r,
    r1: r.r0 === 0 && r.r1 >= rows - 1 ? MAX_ROWS - 1 : r.r1,
    c1: r.c0 === 0 && r.c1 >= cols - 1 ? MAX_COLS - 1 : r.c1,
  });
  const showValidation = async (sh: string, sel: Rect, at: Pos, rule: ValidationRule | undefined, preset?: 'list') => {
    let initial: RuleSpec = rule || preset !== 'list' ? BLANK_RULE : { ...BLANK_RULE, kind: 'list' };
    if (rule) {
      // Las fórmulas de la regla, escritas desde la celda donde se abre el diálogo.
      const res = await sheetsApi.validationRule(id, sh, at.r, at.c);
      if (res.rule) initial = specOf(res.rule);
    }
    setDialog({ kind: 'validation', sheet: sh, ranges: [wholeRect(sel)], at, initial, same: rule && covers(rule, sel) ? ruleRects(rule) : null });
  };
  /** Abre el diálogo para la selección. Como Excel, pregunta antes si la selección tiene varias reglas (se empieza de
   * cero) o celdas con y sin la regla (se amplía a todas). `preset`: «Lista desplegable» empieza con una lista. */
  const openValidation = (preset?: 'list') => {
    if (!sheet || readOnly) return;
    const sh = sheet.id;
    if (multi) {
      // Con varias áreas, la regla nueva vale para todas. Si alguna ya tiene reglas, se empieza de cero (como Excel
      // cuando la selección tiene varias).
      const start = () => setDialog({
        kind: 'validation', sheet: sh, ranges: areas.map(wholeRect), at: target, initial: preset === 'list' ? { ...BLANK_RULE, kind: 'list' } : BLANK_RULE, same: null,
      });
      if (areas.some((x) => rulesIn(rulesOf(sheet), x).length)) setDialog({ kind: 'validationConfirm', text: vt.multiText, okLabel: vt.multiOk, onOk: start });
      else start();
      return;
    }
    const sel = rect;
    const found = rulesIn(rulesOf(sheet), sel);
    const run = (rule: ValidationRule | undefined, at: Pos) => void showValidation(sh, sel, at, rule, preset).catch(fail);
    const first = found[0];
    if (found.length > 1) setDialog({ kind: 'validationConfirm', text: vt.multiText, okLabel: vt.multiOk, onOk: () => run(undefined, target) });
    else if (first && !covers(first, sel)) {
      // Las fórmulas se escriben desde una celda que tenga la regla (la activa, si la tiene).
      const at = ruleAt([first], target.r, target.c) ? target : firstCellIn(first, sel) ?? target;
      setDialog({ kind: 'validationConfirm', text: vt.extendText, okLabel: vt.extendOk, onOk: () => run(first, at) });
    } else run(first, target);
  };
  const saveValidation = async (d: ValidationEdit, spec: RuleSpec | null, all: boolean) => {
    const ranges = (all && d.same ? [...d.same, ...d.ranges] : d.ranges).map(toList);
    // Cada operación lleva hasta 100 rangos; todas van en el mismo cambio (se deshacen juntas).
    const ops: Op[] = [];
    for (let i = 0; i < ranges.length; i += 100) {
      ops.push({ type: 'validation', sheet: d.sheet, ranges: ranges.slice(i, i + 100), at: [d.at.r, d.at.c], rule: spec });
    }
    await wbs.sendChecked(ops);
    notify(interpolate(spec ? vt.applied : vt.removed, { ref: rectLabel(d.ranges[0]!, rows, cols) }));
  };

  /** La lista desplegable de la celda activa (la flecha junto a la celda o Alt+↓). */
  const listAvailable = !!sheet && !readOnly && !wbs.busy && hasList(activeRule);
  const openList = async () => {
    if (!sheet || !listAvailable) return;
    if (editing) commit('none');
    const sh = sheet.id;
    const at = target;
    const el = document.getElementById(`cell-${sh}-${key(at.r, at.c)}`);
    const box = el?.getBoundingClientRect();
    try {
      const res = await sheetsApi.validationList(id, sh, at.r, at.c);
      const cell = cellOf(sh, at.r, at.c);
      const current = cell?.v && wb ? formatValue(cell.v, cell.s?.nf, wb.settings) : cell?.i ?? '';
      setDialog({
        kind: 'validationList', sheet: sh, r: at.r, c: at.c, items: res.items, truncated: res.truncated, current,
        anchor: box ? { left: box.left, top: box.top, bottom: box.bottom, width: box.width } : null,
      });
    } catch (e) {
      fail(e);
    }
  };

  /** «Rodear con un círculo datos no válidos» y «Borrar círculos de validación». */
  const dims = `${rows}x${cols}`;
  const circleInvalid = async () => {
    if (!sheet) return;
    if (!rulesOf(sheet).length) return notify(vt.noRules);
    const sh = sheet.id;
    try {
      const res = await sheetsApi.validationInvalid(id, sh);
      setCircles(res.cells.length ? { sheet: sh, cells: res.cells, dims, revision: res.revision } : null);
      const n = res.cells.length;
      notify(!n ? vt.noneInvalid : res.truncated ? interpolate(vt.circledMore, { n }) : interpolate(vt.circled, { n }));
    } catch (e) {
      fail(e);
    }
  };
  // Después de cada cambio, el círculo de una celda que ya cumple su regla desaparece (como en Excel, no aparecen círculos
  // nuevos hasta volver a pedirlos). Si cambió el tamaño de la hoja (se insertaron o eliminaron filas o columnas), las
  // celdas se movieron: se vuelven a marcar las que no cumplen.
  const circleSheet = circles?.sheet;
  const circleRevision = circles?.revision;
  const circleHome = sheets.find((x) => x.id === circleSheet);
  const circleDims = circleHome ? `${circleHome.row_count}x${circleHome.col_count}` : null;
  useEffect(() => {
    if (!circleSheet || !circleDims || revisionNow === undefined || circleRevision === revisionNow) return;
    let alive = true;
    const h = setTimeout(() => {
      sheetsApi.validationInvalid(id, circleSheet).then((res) => {
        if (!alive) return;
        setCircles((prev) => {
          if (!prev || prev.sheet !== circleSheet) return prev;
          if (prev.dims !== circleDims) return res.cells.length ? { sheet: circleSheet, cells: res.cells, dims: circleDims, revision: res.revision } : null;
          if (res.truncated) return { ...prev, revision: res.revision }; // de las celdas que no se revisaron no se sabe
          const still = new Set(res.cells.map(([r, c]) => key(r, c)));
          const kept = prev.cells.filter(([r, c]) => still.has(key(r, c)));
          return kept.length ? { ...prev, cells: kept, revision: res.revision } : null;
        });
      }, () => undefined);
    }, 250);
    return () => {
      alive = false;
      clearTimeout(h);
    };
  }, [id, circleSheet, circleRevision, circleDims, revisionNow]);

  /** La celda de un aviso de validación; con el nombre de la hoja si no es la que se está viendo. */
  const alertCell = (sheetId: string, r: number, c: number) => {
    const home = sheets.find((x) => x.id === sheetId);
    return home && home.id !== sheet?.id ? `${quoteSheet(home.name)}!${a1(r, c)}` : a1(r, c);
  };

  /** Reintentar (o «No» en una advertencia): vuelve a la celda con lo que se había escrito. */
  const retryTyping = (d: { sheet: string; r: number; c: number; value: string; all?: number[][] }) => {
    setDialog(null); // sin devolver el foco a la cuadrícula: lo toma el editor
    if (!d.all) revealCell(d.sheet, d.r, d.c); // con Ctrl+Enter, lo elegido sigue igual
    setEditing({ value: d.value, mode: 'edit', source: 'cell' });
  };

  const validationCommand = (action: 'dialog' | 'list' | 'circle' | 'clearCircles') => {
    if (action === 'dialog') openValidation();
    else if (action === 'list') openValidation('list');
    else if (action === 'circle') void circleInvalid();
    else {
      setCircles(null);
      notify(vt.circlesCleared);
    }
  };

  // ---- Ir a especial (Inicio → Buscar y seleccionar). El servidor busca; lo encontrado queda como selección de varias
  // áreas (y los objetos de dibujo, elegidos). Devuelve el aviso si no hay nada (el cuadro sigue abierto, como Excel).

  const runSpecial = async (choice: SpecialChoice): Promise<string | null> => {
    if (!sheet) return null;
    const sp = s.special;
    if (editing) commit('none');
    if (choice.kind === 'objects') {
      const ids = drawings.ctl.objects.filter((x) => !x.hidden).map((x) => x.id);
      if (!ids.length) return sp.noObjects;
      closeDialog();
      drawings.ctl.select(ids);
      notify(interpolate(sp.objectsFound, { n: ids.length }));
      return null;
    }
    // Una sola celda (o una celda combinada): se busca en la hoja, como Excel; con un rango o varias áreas, dentro.
    const single = !multi && (area(rect) === 1 || (!!activeMerge && area(activeMerge) === area(rect) && activeMerge.r0 === rect.r0 && activeMerge.c0 === rect.c0));
    const sh = sheet.id;
    try {
      const res = await sheetsApi.special(id, sh, specialRequest(choice, areas, active, single));
      if (!res.areas.length) return sp.none;
      closeDialog();
      setCur({ sheet: sh, sel: fromFound(toRects(res.areas), active) });
      notify(interpolate(res.areas.length > 1 ? sp.foundAreas : sp.foundCells, { n: res.cells, areas: res.areas.length }));
      return null;
    } catch (e) {
      return errorText(e);
    }
  };

  // ---- formato condicional (Inicio → Formato condicional; el servidor guarda las reglas y calcula cómo se ve cada celda)

  const cft = s.condFormat;
  const cfTarget = (): CfTarget | null => {
    if (!sheet) return null;
    // Una regla vale para todas las áreas elegidas (hasta 100, como acepta el servidor).
    if (areas.length > 100) {
      notify(interpolate(s.tooManyAreas, { n: 100 }));
      return null;
    }
    return { sheet: sheet.id, ranges: areas.map(wholeRect), at: target };
  };
  const cfAdd = async (d: CfTarget, spec: CfSpec) => {
    await wbs.sendChecked([{ type: 'cf_add', sheet: d.sheet, ranges: d.ranges.map(toList), at: [d.at.r, d.at.c], rule: spec }]);
    notify(interpolate(cft.applied, { ref: rectLabel(d.ranges[0]!, rows, cols) }));
  };
  const cfNewRule = (type: CfSpec['type'] = 'scale', back = false, initial?: CfSpec) => {
    const d = cfTarget();
    if (d) setDialog({ kind: 'cfRule', mode: 'new', initial: initial ?? blankSpec(type), back, ...d });
  };
  const cfClear = (where: 'selection' | 'sheet') => {
    if (!sheet) return;
    const found = where === 'sheet' ? cfRulesOf(sheet) : areas.flatMap((x) => cfRulesIn(cfRulesOf(sheet), x));
    closeDialog();
    if (!found.length) return notify(cft.nothingToClear);
    // Cada operación lleva hasta 100 áreas; todas van en el mismo cambio (se deshacen juntas).
    const ops: Op[] = [];
    for (let i = 0; i < areas.length; i += 100) ops.push({ type: 'cf_clear', sheet: sheet.id, ranges: areas.slice(i, i + 100).map((x) => toList(wholeRect(x))) });
    wbs.sendChecked(where === 'sheet' ? [{ type: 'cf_clear', sheet: sheet.id }] : ops).then(() => notify(where === 'sheet' ? cft.clearedSheet : cft.clearedSelection), fail);
  };
  // Administrar reglas: las reglas de la hoja con sus fórmulas escritas desde la celda activa (se vuelven a leer
  // después de cada cambio).
  const managing = dialog?.kind === 'cfManage' ? sheetId : null;
  const [cfViews, setCfViews] = useState<{ sheet: string; rules: CfRule[] } | null>(null);
  useEffect(() => {
    if (!managing || revisionNow === undefined) return;
    let alive = true;
    sheetsApi.condRules(id, managing, target.r, target.c).then(
      (res) => alive && setCfViews({ sheet: managing, rules: res.rules }),
      (e: unknown) => alive && notify(errorText(e)),
    );
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- se vuelven a leer con cada cambio del libro, no con cada aviso
  }, [id, managing, revisionNow, target.r, target.c]);

  // ---- Inicio → Insertar celdas / Eliminar celdas

  /** Inserta o elimina con lo elegido; si la hoja cambió mientras el diálogo estaba abierto, no hace nada. */
  const runShift = (sheetTo: string, r: Rect, mode: ShiftMode, choice: ShiftChoice) => {
    if (!sheet || sheet.id !== sheetTo) return;
    const ops = shiftOps(sheet, r, mode, choice);
    if (!ops) return notify(s.tooManyBands);
    if (ops.length) void send(ops);
  };

  /** Como Excel: con filas o columnas completas seleccionadas las inserta o elimina directamente; si no, pregunta hacia
   * dónde se desplazan las demás celdas. */
  const shiftCells = (mode: ShiftMode) => {
    if (!sheet) return;
    const whole = wholeLines(sheet, rect);
    if (whole) runShift(sheet.id, rect, mode, whole);
    else setDialog({ kind: 'shiftCells', mode, sheet: sheet.id, rect, initial: defaultShift(mode, rect) });
  };

  // ---- esquema (Datos → Agrupar, Desagrupar, Mostrar u Ocultar detalle) y subtotales

  const so = s.outline;
  const st = s.subtotal;
  const lineName = (axis: OutlineAxis, i: number) => (axis === 'row' ? String(i + 1) : colLetters(i));
  const runGroup = (sh: string, r: Rect, mode: 'group' | 'ungroup', axis: OutlineAxis) => {
    const [start, end] = axis === 'row' ? [r.r0, r.r1] : [r.c0, r.c1];
    wbs.sendChecked([{ type: mode === 'group' ? 'outline_group' : 'outline_ungroup', sheet: sh, axis, start, end }]).then(() => {
      const text = mode === 'group' ? (axis === 'row' ? so.groupedRows : so.groupedCols) : axis === 'row' ? so.ungroupedRows : so.ungroupedCols;
      notify(interpolate(text, { from: lineName(axis, start), to: lineName(axis, end) }));
    }, fail);
  };
  /** El botón «−»/«+» de un grupo (también Mostrar u Ocultar detalle). */
  const toggleGroup = (axis: OutlineAxis, index: number, level: number, collapse: boolean) => {
    if (!sheet || readOnly) return;
    if (editing) commit('none');
    wbs.sendChecked([{ type: 'outline_toggle', sheet: sheet.id, axis, index, level, collapse }]).then(() => undefined, fail);
  };
  /** Los botones de nivel (1, 2, 3…) del esquema. */
  const showOutlineLevel = (axis: OutlineAxis, level: number) => {
    if (!sheet || readOnly) return;
    if (editing) commit('none');
    wbs.sendChecked([{ type: 'outline_show', sheet: sheet.id, axis, level }]).then(() => undefined, fail);
  };
  /** Datos → Mostrar u Ocultar detalle: el grupo de la celda activa (de filas o, si no hay, de columnas; con columnas
   * completas seleccionadas, de columnas). */
  const detailCommand = (show: boolean) => {
    if (!sheet) return;
    const o = sheet.outline;
    const whole = wholeLines(sheet, rect);
    const tries: [OutlineAxis, number, number][] = [];
    if (whole !== 'col') tries.push(['row', target.r, sheet.row_count]);
    if (whole !== 'row') tries.push(['col', target.c, sheet.col_count]);
    for (const [axis, i, count] of tries) {
      const g = show ? showTarget(o, axis, i, count) : hideTarget(o, axis, i, count);
      if (g) return toggleGroup(axis, g.start, g.level, !show);
    }
    notify(!hasOutline(o) ? so.noOutline : show ? so.noHidden : so.noGroup);
  };
  const outlineCommand = (action: OutlineAction) => {
    if (!sheet || readOnly) return;
    const sh = sheet.id;
    if (action === 'group' || action === 'ungroup') {
      // Como Excel: con filas o columnas completas seleccionadas, directo; si no, pregunta.
      const whole = wholeLines(sheet, rect);
      if (whole) runGroup(sh, rect, action, whole);
      else setDialog({ kind: 'group', mode: action, sheet: sh, rect });
    } else if (action === 'showDetail' || action === 'hideDetail') {
      detailCommand(action === 'showDetail');
    } else if (action === 'clear') {
      if (!hasOutline(sheet.outline)) return notify(so.noOutline);
      wbs.sendChecked([{ type: 'outline_clear', sheet: sh }]).then(() => notify(so.cleared), fail);
    } else {
      setDialog({ kind: 'outlineSettings', sheet: sh });
    }
  };
  /** Datos → Subtotales, como Excel: con una celda, la lista es la región de datos que la rodea; con varias, la
   * selección. La primera fila son los encabezados. */
  const openSubtotals = async () => {
    if (!sheet || readOnly) return;
    const sh = sheet.id;
    const one = area(rect) === 1;
    try {
      const region = await sheetsApi.region(id, sh, one ? { r0: target.r, c0: target.c, r1: target.r, c1: target.c } : rect, one);
      const list = rectOf(region.range);
      if (region.empty || list.r1 <= list.r0) return notify(st.nothing);
      const columns = Array.from({ length: list.c1 - list.c0 + 1 }, (_, k) => {
        const index = list.c0 + k;
        return { index, name: region.labels[k]?.trim() || interpolate(st.column, { col: colLetters(index) }) };
      });
      const initial = { ...defaultSubtotal(list), below: summaryAfter(sheet.outline, 'row') };
      setSelection({ active: contains(list, target.r, target.c) ? target : { r: list.r0, c: list.c0 }, anchor: { r: list.r0, c: list.c0 }, focus: { r: list.r1, c: list.c1 } });
      setDialog({ kind: 'subtotals', sheet: sh, list, columns, initial });
    } catch (e) {
      fail(e);
    }
  };
  /** Después de agregar o quitar subtotales queda seleccionada la lista (con sus filas nuevas), como en Excel. */
  const selectList = (range: [number, number, number, number]) => {
    const r = rectOf(range);
    setSelection({ active: { r: r.r0, c: r.c0 }, anchor: { r: r.r0, c: r.c0 }, focus: { r: r.r1, c: r.c1 } });
    return r;
  };
  const applySubtotals = (d: { sheet: string; list: Rect }, spec: SubtotalSpec) => {
    closeDialog();
    wbs.sendChecked([subtotalOp(d.sheet, d.list, spec)]).then((res) => {
      const info = res.info?.subtotals;
      if (info) notify(interpolate(st.added, { n: info.groups ?? 0, ref: rectLabel(selectList(info.range), rows, cols) }));
    }, fail);
  };
  const removeSubtotals = (d: { sheet: string; list: Rect }) => {
    closeDialog();
    wbs.sendChecked([{ type: 'subtotals_remove', sheet: d.sheet, range: toList(d.list) }]).then((res) => {
      const info = res.info?.subtotals;
      if (info) notify(interpolate(st.removed, { ref: rectLabel(selectList(info.range), rows, cols) }));
    }, fail);
  };
  const outlineLabels = {
    lane: (axis: OutlineAxis) => (axis === 'row' ? so.laneRows : so.laneCols),
    level: (axis: OutlineAxis, n: number) => interpolate(axis === 'row' ? so.levelRows : so.levelCols, { n }),
    toggle: (axis: OutlineAxis, collapse: boolean, from: string, to: string) => interpolate(
      axis === 'row' ? (collapse ? so.collapseRows : so.expandRows) : collapse ? so.collapseCols : so.expandCols, { from, to },
    ),
  };

  // ---- tablas (Insertar → Tabla e Inicio → Dar formato como tabla)

  const tt = s.tables;
  const styleName = useStyleName();
  const activeTable = sheet ? tableAt(tablesOf(sheet), target.r, target.c) : undefined;
  /** Abre «Crear tabla» con lo que propone Excel: con una sola celda, la región de datos que la rodea; con varias, la
   * selección (con columnas o filas completas, solo hasta donde hay datos). Y si la primera fila parecen encabezados. */
  const openCreateTable = async (mode: 'insert' | 'format', style: string | null) => {
    if (!sheet || readOnly) return;
    const sh = sheet.id;
    const sel = rect;
    const one = sel.r0 === sel.r1 && sel.c0 === sel.c1;
    const whole = (sel.r0 === 0 && sel.r1 >= rows - 1) || (sel.c0 === 0 && sel.c1 >= cols - 1);
    try {
      const region = await sheetsApi.region(id, sh, sel, one);
      setDialog({ kind: 'createTable', sheet: sh, mode, style, range: one || whole ? rectOf(region.range) : sel, header: !region.empty && region.header });
    } catch (e) {
      fail(e);
    }
  };
  const tableCommand = (action: 'insert' | 'format' | 'rename' | 'resize' | 'convert') => {
    if (action === 'format') return setDialog({ kind: 'tableStyles' });
    if (action === 'insert') return void openCreateTable('insert', DEFAULT_TABLE_STYLE);
    const table = activeTable;
    if (!sheet || !table || readOnly) return;
    const sh = sheet.id;
    if (action === 'rename') {
      setDialog({ kind: 'prompt', label: tt.renamePrompt, initial: table.name, onOk: (v) => {
        if (!v.trim() || v.trim() === table.name) return;
        wbs.sendChecked([{ type: 'table_update', sheet: sh, id: table.id, name: v.trim() }])
          .then(() => notify(interpolate(tt.renamed, { name: v.trim() })), fail);
      } });
    } else if (action === 'resize') setDialog({ kind: 'resizeTable', sheet: sh, id: table.id });
    else {
      setDialog({ kind: 'confirm', message: interpolate(tt.convertConfirm, { name: table.name }), onOk: () => {
        wbs.sendChecked([{ type: 'table_delete', sheet: sh, id: table.id }])
          .then((res) => notify(interpolate(res.info?.table_plain ? tt.convertedPlain : tt.converted, { name: table.name })), fail);
      } });
    }
  };
  /** Diseño de tabla → Opciones de estilo: cada casilla se activa o se desactiva en la tabla de la celda activa. */
  const tableOption = (option: TableOption) => {
    const table = activeTable;
    if (!sheet || !table || readOnly) return;
    setTableOption(sheet.id, table, option);
  };
  function setTableOption(sh: string, table: Table, option: TableOption) {
    // Como Excel, los botones de filtro van en la fila de encabezado: sin ella no hay botones que mostrar.
    if (option === 'filter_button' && !table.header) return notify(interpolate(tt.filterNeedsHeader, { name: table.name }));
    const on = option === 'filter_button' ? !hasFilterButtons(table) : !table[option];
    const label = (s.cmd as Record<string, string>)[OPTION_COMMANDS[option]] ?? option;
    wbs.sendChecked([{ type: 'table_update', sheet: sh, id: table.id, [option]: on }])
      .then(() => notify(interpolate(tt.option, { option: label, state: on ? tt.on : tt.off, name: table.name })), fail);
  }
  const resizeTable = async (sh: string, tableId: string, range: Rect) => {
    const res = await wbs.sendChecked([{ type: 'table_update', sheet: sh, id: tableId, range: toList(range) }]);
    const table = res.sheets.find((x) => x.id === sh)?.tables?.find((x) => x.id === tableId);
    if (table) notify(interpolate(tt.resized, { name: table.name, ref: rectLabel(tableRect(table), rows, cols) }));
  };

  /** La fila de totales: en cada celda, la flecha (o Alt+↓) abre la lista de funciones de Excel, que escribe la fórmula
   * SUBTOTALES de su columna (o la borra con «Ninguno»). */
  const totalsHere = sheet ? totalsCellAt(tablesOf(sheet), target.r, target.c) : null;
  const totalsAvailable = !!totalsHere && !readOnly && !wbs.busy;
  const openTotals = () => {
    if (!sheet || !totalsHere || !totalsAvailable || !wb) return;
    if (editing) commit('none');
    const { table, column } = totalsHere;
    const sep = wb.settings.decimal === ',' ? ';' : ',';
    const items: ListChoice[] = [
      { text: tt.totalFns.none, input: '' },
      ...TOTAL_CHOICES.map((fn) => ({ text: tt.totalFns[fn], input: subtotalFormula(table.name, column.name, fn, fnLang, sep) })),
    ];
    const more: ListChoice = { text: tt.totalFns.more, input: '' };
    const input = cellOf(sheet.id, target.r, target.c)?.i ?? '';
    const fn = totalChoiceOf(input, table.name, column.name);
    const el = document.getElementById(`cell-${sheet.id}-${key(target.r, target.c)}`);
    const box = el?.getBoundingClientRect();
    setDialog({
      kind: 'totalsList', sheet: sheet.id, r: target.r, c: target.c, items: [...items, more], more,
      current: fn ? tt.totalFns[fn] : input ? '' : tt.totalFns.none,
      anchor: box ? { left: box.left, top: box.top, bottom: box.bottom, width: box.width } : null,
    });
  };
  /** Un estilo de la galería: se aplica a la tabla de la celda activa o, si no hay, se pregunta dónde están los datos. */
  const pickTableStyle = (style: string | null) => {
    if (!sheet) return;
    const table = activeTable;
    if (!table) return void openCreateTable('format', style);
    closeDialog();
    wbs.sendChecked([{ type: 'table_update', sheet: sheet.id, id: table.id, style }])
      .then(() => notify(interpolate(tt.styled, { name: table.name, style: styleName(style) })), fail);
  };
  // ---- Formato → Colores alternos (reglas de formato condicional; ver model/banding.ts)

  /** Como «Crear tabla»: con una sola celda, la región de datos que la rodea; con varias, la selección. */
  const openBanding = async () => {
    if (!sheet || readOnly) return;
    const sh = sheet.id;
    const sel = rect;
    const one = sel.r0 === sel.r1 && sel.c0 === sel.c1;
    const whole = (sel.r0 === 0 && sel.r1 >= rows - 1) || (sel.c0 === 0 && sel.c1 >= cols - 1);
    try {
      const region = one || whole ? rectOf((await sheetsApi.region(id, sh, sel, one)).range) : sel;
      setDialog({ kind: 'banding', sheet: sh, rect: region });
    } catch (e) {
      fail(e);
    }
  };
  const applyBanding = async (b: Banding): Promise<string | null> => {
    if (!sheet || !wb) return null;
    const ops = bandingOps(sheet.id, b, sheet.cond_formats, wb.settings.decimal === ',' ? ';' : ',');
    if (!ops) return s.banding.tooSmall;
    try {
      await wbs.sendChecked(ops);
    } catch (e) {
      return errorText(e);
    }
    notify(s.banding.applied);
    return null;
  };
  const removeBanding = async (r: Rect): Promise<string | null> => {
    if (!sheet) return null;
    const ids = bandRulesIn(sheet.cond_formats, r).map((x) => x.id);
    if (!ids.length) return s.banding.none;
    try {
      await wbs.sendChecked([{ type: 'cf_delete', sheet: sheet.id, ids }]);
    } catch (e) {
      return errorText(e);
    }
    notify(s.banding.removed);
    return null;
  };

  const createTable = async (d: CreateTable, range: Rect, header: boolean) => {
    const res = await wbs.sendChecked([{ type: 'table_add', sheet: d.sheet, range: toList(range), header, style: d.style }]);
    const made = res.info?.table;
    const table = made && res.sheets.find((x) => x.id === d.sheet)?.tables?.find((x) => x.id === made.id);
    if (table) notify(interpolate(tt.created, { name: table.name, ref: rectLabel(tableRect(table), rows, cols) }));
  };

  // ---- tablas dinámicas (Insertar → Tabla dinámica y las pestañas Analizar y Diseño de tabla dinámica)

  const dataTools = useDataTools({
    workbookId: id, wb: wb ?? null, sheets, sheet, target, rect, areas, readOnly, activeTable, send: wbs.sendChecked, notify, describeError: errorText, focusGrid,
  });

  const ai = useAI({
    workbookId: id, revision: wb?.revision ?? 0, sheet, target, rect, readOnly, canUndo: wbs.canUndo, undo: wbs.undo, saved: wbs.saved, applyRemote: wbs.applyRemote,
    notify, describeError: errorText, goTo: goToRange, focusGrid,
  });

  const pivots = usePivots({
    workbookId: id, wb: wb ?? null, sheets, sheet, target, rect, readOnly, activeTable, send: wbs.sendChecked, notify, describeError: errorText, focusGrid,
    goTo: goToRange,
    // Gráfico dinámico de la tabla dinámica activa: a su derecha (dos columnas después), con su esquina en su primera fila.
    onPivotChart: (p: Pivot) => {
      if (!sheet) return;
      const box = p.range ?? [p.r, p.c, p.r, p.c];
      const at = { r: box[0], c: Math.min(box[3] + 2, sheet.col_count - 1) };
      setDialog({ kind: 'chartPivot', pivot: p.id, slots: p.chart?.series?.length ?? 0, at });
    },
    // Insertar → Gráfico dinámico sobre datos: el gráfico (vacío hasta que la tabla dinámica tenga valores) va con ella.
    pivotChartOp: (where: string, pivotId: string, r: number, c: number) => {
      const target0 = where === 'new' ? undefined : sheets.find((x) => x.id === where);
      const fields = newPivotChart(pivotId, variantById('columnClustered')!, 0);
      const obj: ChartDrawing = {
        id: newId(), alt: '', x: 0, y: 0, rot: 0, fh: false, fv: false, hidden: false, group: null,
        name: nextName(objectsOf(target0?.objects), dd.base.chart), ...fields, kind: 'chart',
        r, c: Math.min(c + 4, (target0?.col_count ?? 26) - 1), w: CHART_W, h: CHART_H,
      };
      return { type: 'objects_put', sheet: where, objects: [obj] };
    },
  });

  const ctx: CommandContext | null = sheet && wb ? {
    sheet, rect, areas, active: target, activeStyle: activeCell?.s ?? null,
    send: (ops) => send(ops),
    style: applyStyle,
    clipboard: (action) => void clipboard.copy(action === 'cut'),
    paste: (mode) => void clipboard.paste(mode),
    painter: () => {
      if (painter) setPainter(null);
      else {
        setPainter({ sheet: sheet.id, rect });
        notify(s.painterOn);
      }
    },
    undo: wbs.undo,
    redo: wbs.redo,
    go: (path) => navigate(path),
    newWindow: () => void window.open(`/sheets/${id}`, '_blank', 'noopener'),
    ask: (label, initial, onOk) => setDialog({ kind: 'prompt', label, initial, onOk }),
    dialog: (kind) => setDialog({ kind }),
    exportAs: (format) => setDialog({ kind: 'export', format }),
    notify,
    zoom: (z) => setZoom((prev) => clamp(typeof z === 'function' ? z(prev) : z, 0.5, 2)),
    zoomToSelection,
    toggle: (what) => setView((v) => ({ ...v, [what]: !v[what] })),
    fullscreen,
    selectRange,
    workbook,
    addSheet,
    fill,
    functions: (family) => setDialog({ kind: 'functions', family }),
    autosum,
    refStyle,
    trace: () => setDialog({ kind: 'trace' }),
    errorCheck: () => setDialog({ kind: 'errors' }),
    evaluateFormula: () => {
      if (!activeCell?.i?.startsWith('=')) notify(s.evaluate.notFormula);
      else setDialog({ kind: 'evaluate', sheet: sheet.id, name: sheet.name, r: target.r, c: target.c });
    },
    watchWindow: () => setWatching((w) => !w),
    split: toggleSplit,
    customViews: () => setDialog({ kind: 'customViews' }),
    symbol: () => setDialog({ kind: 'symbol' }),
    accessibility: () => setDialog({ kind: 'accessibility' }),
    spelling: () => sheet && setDialog({ kind: 'spelling', sheet: sheet.id, name: sheet.name }),
    alternatingColors: () => void openBanding(),
    checkbox: () => insertCheckboxes(),
    imageInCell: () => imageInCell(),
    special: (kind) => (kind ? void runSpecial({ ...DEFAULT_SPECIAL, kind }).then((problem) => problem && notify(problem)) : setDialog({ kind: 'special' })),
    findReplace: openFind,
    sort: (mode) => void sort(mode),
    filter: filterCommand,
    advancedFilter: () => void openAdvanced(),
    validation: validationCommand,
    condFormat: () => setDialog({ kind: 'cfMenu' }),
    cellStyles: () => setDialog({ kind: 'cellStyles' }),
    link: openLink,
    tables: tableCommand,
    tableOption,
    shiftCells,
    outline: outlineCommand,
    subtotals: () => void openSubtotals(),
    calc,
    objects: objectCommand,
    charts: chartCommand,
    pivots: pivots.command,
    dataTools: dataTools.command,
    ai: ai.command,
    slicers: (command) => slicers.command(command, drawings),
    pageSetup: (section) => setDialog({ kind: 'pageSetup', section }),
    pageView: (mode) => setView((v) => ({ ...v, pageBreaks: mode === 'pageBreak' })),
    t: {
      goToPrompt: s.goToPrompt, rowHeightPrompt: s.rowHeightPrompt, colWidthPrompt: s.colWidthPrompt, invalidRef: s.invalidRef,
      printAreaSet: s.printAreaSet, pageBreakAdded: s.pageBreakAdded, pageBreakHint: s.pageBreakHint, tooManyBands: s.tooManyBands,
    },
  } : null;

  const raw: Record<string, () => void> = ctx ? { ...availableHandlers(ctx), undo: wbs.undo, redo: wbs.redo } : {};
  // Antes de cualquier comando se guarda lo que se estaba escribiendo (así nada cae en otra celda).
  const handlers: Record<string, () => void> = Object.fromEntries(
    Object.entries(raw).map(([k, fn]) => [k, () => {
      if (readOnly && !READ_ONLY_OK.has(k)) return;
      if (editing) commit('none');
      // Como Excel: lo que solo funciona con un rango no se hace a medias con varias áreas elegidas.
      if (multi && SINGLE_AREA_ONLY.has(k)) return notify(s.multiSelection);
      // Inmovilizar reemplaza la división de la ventana (las dos cosas no van juntas, como en Excel).
      if (sheet && (k === 'freezePanes' || k === 'freezeTopRow' || k === 'freezeFirstCol')) setSplit(sheet.id, null);
      fn();
    }]),
  );

  const openMenuAtActive = () => {
    const el = document.getElementById(`cell-${sheetId}-${key(target.r, target.c)}`);
    const box = (el ?? boxRef.current)?.getBoundingClientRect();
    setMenu({ x: box ? box.left + 8 : 80, y: box ? box.bottom : 120, target: 'cell' });
  };

  const onKeyCommand = (e: KeyboardEvent<HTMLDivElement>): boolean => {
    if (!sheet) return false;
    const ctrl = e.ctrlKey || e.metaKey;
    const k = e.key.toLowerCase();
    if (e.altKey && e.key === 'ArrowDown' && totalsAvailable) {
      openTotals();
      return true;
    }
    if (e.altKey && e.key === 'ArrowDown') {
      // Como Excel: Alt+↓ abre la lista desplegable de la celda (el filtro de un título lo atiende la cuadrícula antes).
      if (listAvailable) void openList();
      return listAvailable;
    }
    if (e.key === 'Escape') {
      if (painter) setPainter(null);
      else if (clipboard.clip) clipboard.clearClip();
      else return false;
      return true;
    }
    if (painter && e.key === 'Enter') {
      applyPainter();
      return true;
    }
    if (ctrl && e.shiftKey && k === 'v') {
      clipboard.pasteValuesNext();
      return false;
    }
    if (ctrl && (k === 'c' || k === 'x' || k === 'v')) return false; // los atienden los eventos copy/cut/paste
    if (ctrl && k === 'a') {
      setSelection({ active: { r: 0, c: 0 }, anchor: { r: 0, c: 0 }, focus: { r: sheet.row_count - 1, c: sheet.col_count - 1 } });
      return true;
    }
    if (e.key === ' ' && !ctrl && !e.shiftKey && !e.altKey && !editing && toggleChecks()) return true;
    if (e.key === ' ' && (ctrl || e.shiftKey)) {
      const r = rect;
      setSelection(ctrl
        ? { active, anchor: { r: 0, c: r.c0 }, focus: { r: sheet.row_count - 1, c: r.c1 } }
        : { active, anchor: { r: r.r0, c: 0 }, focus: { r: r.r1, c: sheet.col_count - 1 } });
      return true;
    }
    if (e.key === 'F9' && !ctrl) {
      handlers.calcNow?.();
      return true;
    }
    if (e.key === 'F3' && e.shiftKey) {
      handlers.insertFunction?.();
      return true;
    }
    // Como Hojas de cálculo de Google: Alt+Intro abre el vínculo de la celda activa.
    if (e.altKey && !ctrl && !e.shiftKey && e.key === 'Enter' && activeLink) {
      followLink(activeLink);
      return true;
    }
    if (e.altKey && e.key === '=') {
      handlers.autosum?.();
      return true;
    }
    if (ctrl && !e.altKey && !e.shiftKey && (k === 'f' || k === 'h')) {
      openFind(k === 'h' ? 'replace' : 'find');
      return true;
    }
    if (ctrl && !e.altKey && !e.shiftKey && k === 'e') {
      handlers.flashFill?.();
      return true;
    }
    // Como Excel: Ctrl++ inserta celdas y Ctrl+- las elimina (con filas o columnas completas, esas filas o columnas).
    if (ctrl && !e.altKey && (e.key === '+' || e.code === 'NumpadAdd')) {
      handlers.insertCells?.();
      return true;
    }
    if (ctrl && !e.altKey && !e.shiftKey && (e.key === '-' || e.code === 'NumpadSubtract')) {
      handlers.deleteCells?.();
      return true;
    }
    if (ctrl && (e.key === '`' || e.code === 'Backquote')) {
      handlers.showFormulas?.();
      return true;
    }
    if (e.key === 'ContextMenu' || (e.shiftKey && e.key === 'F10')) {
      openMenuAtActive();
      return true;
    }
    // Como Excel: Alt+Shift+→ agrupa y Alt+Shift+← desagrupa.
    if (e.altKey && e.shiftKey && !ctrl && (e.key === 'ArrowRight' || e.key === 'ArrowLeft')) {
      handlers[e.key === 'ArrowRight' ? 'group' : 'ungroup']?.();
      return true;
    }
    const shortcuts: Record<string, string> = {
      g: 'goTo', s: 'save', z: 'undo', y: 'redo', b: 'bold', i: 'italic', u: 'underline', '5': 'strike', d: 'fillDown', r: 'fillRight', k: 'link',
      '8': 'outlineSymbols',
    };
    if (ctrl && e.shiftKey && k === 'z') {
      handlers.redo?.();
      return true;
    }
    if (ctrl && e.shiftKey && !e.altKey && k === 'l') {
      handlers.filter?.();
      return true;
    }
    const cmd = ctrl && !e.shiftKey && !e.altKey ? shortcuts[k] : undefined;
    if (cmd) {
      handlers[cmd]?.();
      return true;
    }
    if (!ctrl && !e.altKey && (e.key === 'Delete' || e.key === 'Backspace') && !readOnly) {
      handlers.clearContents?.();
      return true;
    }
    return false;
  };

  // Un atajo con Ctrl que cae en la página y no en un control (por ejemplo, justo al cerrar un cuadro, antes de que el
  // foco vuelva a la hoja en el siguiente cuadro de animación) llega igual a la hoja: Ctrl+Z nunca se pierde.
  const strayKey = useRef<(e: globalThis.KeyboardEvent) => void>(() => undefined);
  useEffect(() => {
    strayKey.current = (e) => {
      const loose = e.target === document.body || e.target === document.documentElement;
      if (!loose || e.defaultPrevented || !(e.ctrlKey || e.metaKey) || dialog || document.querySelector('[aria-modal="true"]')) return;
      const grid = gridEl();
      if (!grid) return;
      grid.focus({ preventScroll: true });
      // Solo se leen la tecla y los modificadores, que el evento del navegador también tiene.
      if (onKeyCommand(e as unknown as KeyboardEvent<HTMLDivElement>)) e.preventDefault();
    };
  });
  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => strayKey.current(e);
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, []);

  const menuEntries = (targetKind: 'cell' | 'row' | 'col' | 'object'): MenuEntry[] => {
    const ids: string[] = targetKind === 'object' ? [] : ['cut', 'copy', 'paste', 'pasteValues', 'pasteFormats', 'sep'];
    if (targetKind === 'object') {
      const one = drawings.chosen.length === 1 ? drawings.chosen[0]! : null;
      if (one && (one.kind === 'shape' || one.kind === 'text') && one.shape !== 'line' && one.shape !== 'arrow') ids.push('editText');
      if (one?.kind === 'chart') ids.push('changeChartType', 'selectData', 'saveChartImage', 'sep');
      ids.push('duplicateObjects', 'deleteObjects', 'sep', 'bringToFront', 'sendToBack', 'groupObjects', 'ungroupObjects', 'sep', 'objectFormat', 'altText', 'selectionPane');
    } else if (targetKind === 'row') ids.push('insertRowAbove', 'insertRowBelow', 'deleteRows', 'sep', 'clearContents', 'hideRows', 'unhideRows', 'rowHeight');
    else if (targetKind === 'col') ids.push('insertColLeft', 'insertColRight', 'deleteCols', 'sep', 'clearContents', 'hideCols', 'unhideCols', 'colWidth');
    else ids.push('insertCells', 'deleteCells', 'insertRowAbove', 'insertColLeft', 'deleteRows', 'deleteCols', 'sep', 'clearContents', 'clearFormats', 'merge', 'unmerge', 'sep', 'fillDown', 'fillRight', 'sep', 'sortAsc', 'sortDesc', 'sort', 'filter', 'sep', 'link');
    const labels = s.cmd as Record<string, string>;
    return ids.map((x) => (x === 'sep' ? 'sep' : { id: x, label: labels[x] ?? x, disabled: readOnly && !READ_ONLY_OK.has(x) }));
  };

  // ---- carga de lo visible y estadísticas de la selección

  const onViewport = useCallback((r: Rect) => {
    void epoch; // al vaciarse la caché cambia `epoch` y la cuadrícula vuelve a pedir lo visible
    if (sheetId) void ensure(sheetId, r);
  }, [ensure, sheetId, epoch]);

  useEffect(() => {
    // Lo elegido se carga para las estadísticas (con varias áreas, si entre todas no son demasiados bloques).
    if (!sheetId || (areas.length === 1 && area(rect) < 2)) return;
    if (areas.reduce((n, x) => n + blockCount(x), 0) <= 40) for (const x of areas) void ensure(sheetId, x);
  }, [ensure, sheetId, rect, areas, epoch]);

  const stats: Stats | null = useMemo(() => {
    void version; // se recalcula cuando llegan celdas
    if (!sheetId || (areas.length === 1 && area(rect) < 2) || !areas.every((x) => isLoaded(sheetId, x))) return null;
    let count = 0;
    let nums = 0;
    let sum = 0;
    let min = Infinity;
    let max = -Infinity;
    const visit = (cell: Cell | undefined) => {
      if (!cell?.i) return;
      count++;
      if (cell.v?.t === 'n') {
        nums++;
        sum += cell.v.v;
        min = Math.min(min, cell.v.v);
        max = Math.max(max, cell.v.v);
      }
    };
    // Como Excel, las filas que oculta el filtro no cuentan. Con varias áreas, una celda que está en dos cuenta una vez.
    const m = loadedCells(sheetId);
    const seen = areas.length > 1 ? new Set<string>() : null;
    const once = (cell: Cell | undefined) => {
      if (!cell || !seen) return visit(cell);
      const k = key(cell.r, cell.c);
      if (seen.has(k)) return;
      seen.add(k);
      visit(cell);
    };
    for (const x of areas) {
      if (area(x) <= m.size) {
        for (let r = x.r0; r <= x.r1; r++) {
          if (filteredOut(filtered, r)) continue;
          for (let c = x.c0; c <= x.c1; c++) once(m.get(key(r, c)));
        }
      } else for (const cell of m.values()) if (contains(x, cell.r, cell.c) && !filteredOut(filtered, cell.r)) once(cell);
    }
    return { count, nums, sum, avg: nums ? sum / nums : 0, min: nums ? min : 0, max: nums ? max : 0 };
  }, [sheetId, rect, areas, version, isLoaded, loadedCells, filtered]);

  const labels = useMemo(
    () => ({
      grid: s.grid, formulaPending: s.formulaPending, checked: s.checkboxOn, unchecked: s.checkboxOff, suggestions: s.suggestedFunctions, cell: (ref: string, value: string) => interpolate(s.cellLabel, { ref, value: value || s.emptyCell }),
      error: (code: string) => `${code}: ${errorHelp(s.cellErrors as Record<string, string>, code)}`,
    }),
    [s],
  );
  const splitLabels: SplitLabels = s.splitView;

  // ---- dibujo

  if (wbs.error != null) {
    const e = wbs.error;
    const demo = e instanceof ApiError && e.code === 'demo.server_only';
    const missing = e instanceof ApiError && e.status === 404;
    return (
      <>
        <PageHeader title={s.title} />
        <ErrorState title={demo ? s.demoOnly : missing ? s.notFound : errorMessage(t, e)} onRetry={demo || missing ? undefined : () => void wbs.reload()} />
        <p className="rc-row"><Link className="rc-btn rc-btn--glass rc-btn--sm" to="/sheets">{s.backToBooks}</Link></p>
      </>
    );
  }
  if (!wb || !sheet) {
    return (
      <div className="rc-sheet-app" aria-busy="true">
        <h1 className="sr-only">{s.title}</h1>
        <Skeleton height={420} />
      </div>
    );
  }

  const saveLabel = wbs.save === 'saving' ? s.saving : wbs.save === 'offline' ? s.offline : wbs.save === 'error' ? s.saveError : s.saved;
  // Como Excel, con varias áreas el cuadro de nombre muestra la celda activa.
  const address = multi || (activeMerge && area(rect) === area(activeMerge) && rect.r0 === activeMerge.r0 && rect.c0 === activeMerge.c0)
    ? a1(target.r, target.c) : rectLabel(rect, sheet.row_count, sheet.col_count);
  const closeDialog = () => {
    setDialog(null);
    focusGrid();
  };
  const blocked = readOnly || wbs.busy;

  return (
    <div ref={appRef} className={`rc-sheet-app${painter ? ' is-painting' : ''}`} onKeyDown={(e) => {
      // Ctrl+F / Ctrl+H también desde la barra de fórmulas o los menús (la cuadrícula ya los atiende).
      const k = e.key.toLowerCase();
      if (e.defaultPrevented || !(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey || (k !== 'f' && k !== 'h')) return;
      e.preventDefault();
      openFind(k === 'h' ? 'replace' : 'find');
    }}>
      <header className="rc-sheet-head">
        <Link to="/sheets" className="rc-sheet-tool" aria-label={s.backToBooks} title={s.backToBooks}><FileSpreadsheet size={18} /></Link>
        <h1 className="rc-sheet-title">
          {readOnly ? wb.name : <button type="button" className="rc-sheet-title__btn" title={s.cmd.rename} onClick={handlers.rename}>{wb.name}</button>}
        </h1>
      </header>
      <MenuBar handlers={handlers} readOnly={readOnly}
        contextual={[
          ...(activeTable ? (['tableDesign'] as const) : []), ...(drawings.chosen.some((o) => o.kind !== 'slicer') ? (['shapeFormat'] as const) : []),
          ...(drawings.chosen.some((o) => o.kind === 'chart') ? (['chartDesign'] as const) : []), ...pivots.contextual,
          ...(drawings.chosen.some((o) => o.kind === 'slicer') ? (['slicerTools'] as const) : []),
        ]}
        checked={{
          ...(activeTable ? tableChecks(activeTable) : {}), outlineSymbols: view.outlineSymbols, watchWindow: watching,
          gridlines: view.gridlines, headings: view.headings, formulaBar: view.formulaBar,
          split: !!split, selectObjects: drawings.ctl.mode?.kind === 'select', selectionPane: drawings.panel?.kind === 'selection', ...pivots.checked,
        }} />
      <Toolbar handlers={handlers} style={activeCell?.s ?? null} onStyle={applyStyle} onBorders={borders} readOnly={readOnly} canUndo={wbs.canUndo}
        canRedo={wbs.canRedo} zoom={zoom} onZoom={(z) => setZoom(clamp(z, 0.5, 2))} painting={!!painter} />
      {view.formulaBar && (
        <FormulaBar address={address} value={editing ? editing.value : activeCell?.i ?? ''} editing={!!editing} readOnly={blocked} fns={fns}
          onAddress={(text) => selectRange(text, true)} names={names}
          onFocusEdit={() => setEditing({ value: activeCell?.i ?? '', mode: 'edit', source: 'bar' })}
          onChange={(v) => setEditing({ value: v, mode: editing?.mode ?? 'edit', source: editing?.source ?? 'bar' })}
          onCommit={(all) => {
            if (all) commitAll();
            else commit('down');
            focusGrid();
          }}
          onCancel={() => {
            setEditing(null);
            focusGrid();
          }} />
      )}
      {readOnly && <p className="rc-sheet-notice">{s.readOnly}</p>}
      {wbs.notice === 'conflict' && (
        <p className="rc-sheet-notice rc-sheet-notice--warn" role="alert">
          <CircleAlert size={14} aria-hidden="true" /> {s.conflict}
          <button type="button" className="rc-sheet-tool" aria-label={s.dismiss} onClick={wbs.clearNotice}><X size={14} /></button>
        </p>
      )}
      {wbs.lastError != null && (
        <p className="rc-sheet-notice rc-sheet-notice--error" role="alert">
          <CircleAlert size={14} aria-hidden="true" /> {errorText(wbs.lastError)}
          <button type="button" className="rc-sheet-tool" aria-label={s.dismiss} onClick={wbs.clearError}><X size={14} /></button>
        </p>
      )}
      {wbs.loadError != null && (
        <p className="rc-sheet-notice rc-sheet-notice--error" role="alert">
          <CircleAlert size={14} aria-hidden="true" /> {s.loadError}
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={() => void wbs.reload()}>{t.common.retry}</button>
        </p>
      )}
      <div ref={boxRef} className="rc-sheet-gridbox" onCopy={clipboard.onCopy} onCut={clipboard.onCut} onPaste={clipboard.onPaste}>
        <SplitView split={split} onSplit={(next) => setSplit(sheet.id, next)} labels={splitLabels} grid={{
          sheet, settings: wb.settings, version, getCell, selection, paint: theme === 'light' ? 'paper' : 'screen',
          onSelect: (sel) => {
            if (editing) commit('none');
            setSelection(sel);
          },
          editing, onEdit: setEditing, onCommit: commit, onCommitAll: commitAll, onViewport, onResize,
          onAutoFit: (axis, index) => void autoFit(axis, index), onContextMenu: (x, y, kind) => setMenu({ x, y, target: kind }),
          onKeyCommand, onCheck: readOnly ? undefined : (r, c) => void toggleChecks({ r, c }), imageSrc: (img) => `/api/workbooks/${id}/images/${img}`,
          onPointerUp: painter ? (sel) => applyPainter(sel) : undefined, zoom, gridlines: view.gridlines, headings: view.headings,
          readOnly: blocked, clipRect: clipboard.clip && clipboard.clip.sheet === sheet.id ? clipboard.clip.rect : null, labels,
          showFormulas: view.showFormulas, fns, names, lang: fnLang, pageLines,
          outline: view.outlineSymbols ? { labels: outlineLabels, readOnly, onToggle: toggleGroup, onLevel: showOutlineLevel } : null,
          filters: filters.map(({ table, filter: f }) => ({
            key: table?.id ?? null, rect: filterRect(f), active: new Set(Object.keys(f.columns).map(Number)), filtering: isFiltering(f), readOnly,
            buttons: !f.advanced,
            label: (c: number, on: boolean) => interpolate(on ? s.filterMenu.buttonActive : s.filterMenu.button, { name: filterName(f, c) }),
          })),
          onFilterMenu: (table, c, box) => void openFilterMenu(table, c, box),
          validation: activeRule || totalsHere ? {
            // En la fila de totales de una tabla, la flecha abre las funciones de totales (como Excel).
            list: totalsHere
              ? totalsAvailable ? interpolate(tt.totalsButton, { cell: a1(target.r, target.c) }) : null
              : listAvailable ? interpolate(vt.listButton, { cell: a1(target.r, target.c) }) : null,
            tip: dialog || !activeRule ? null : inputTip(activeRule),
          } : null,
          onValidationList: () => (totalsHere ? openTotals() : void openList()), circles: circles && circles.sheet === sheet.id ? circles.cells : null,
          getMark: condMarks.getMark, onVisible: condMarks.view,
          link: activeLink && !dialog ? {
            label: linkLabel(activeLink), href: safeHref(activeLink), tip: activeLink.t ?? null,
            labels: { card: s.links.card, opens: s.links.opens, edit: blocked ? null : s.links.edit, remove: blocked ? null : s.links.removeCard },
          } : null,
          onLink: (action) => {
            if (action === 'follow') followLink(activeLink);
            else if (action === 'edit') handlers.link?.();
            else removeLink(sheet.id, activeMerge ?? { r0: target.r, c0: target.c, r1: target.r, c1: target.c });
          },
          onLinkClick: (pos) => {
            const lk = linkAt(pos);
            if (lk) followLink(lk);
            return !!lk;
          },
          drawings: drawings.ctl, pivots: pivots.grid,
        }} />
      </div>
      <SheetTabs sheets={sheets} activeId={sheet.id} readOnly={readOnly} onSelect={(x) => switchSheet(x)} onAdd={addSheet} onAction={onTabAction} />
      <StatusBar stats={stats} save={saveLabel} zoom={zoom} mode={wb.settings.calc === 'manual' ? s.manualMode : null}
        filter={countedFilter ? interpolate(s.filterMenu.records, filterCounts(countedFilter.filter)) : null} />
      {toast && (
        <div className="rc-sheet-toast" role="status">
          <span>{toast}</span>
          <button type="button" className="rc-sheet-tool" aria-label={s.dismiss} onClick={dismissToast}><X size={14} /></button>
        </div>
      )}
      {menu && (
        <ContextMenu x={menu.x} y={menu.y} label={s.contextMenu} items={menuEntries(menu.target)} onPick={(x) => handlers[x]?.()}
          onClose={() => {
            setMenu(null);
            focusGrid();
          }} />
      )}
      {find && (
        <FindPanel workbookId={id} sheets={sheets} sheetId={sheet.id} rect={rect} at={{ sheet: sheet.id, r: target.r, c: target.c }}
          revision={wb.revision} mode={find.mode} focusKey={find.key} readOnly={readOnly} initial={lastFind}
          onMode={(mode) => setFind((f) => (f ? { ...f, mode } : f))} onGo={revealCell} replace={(op) => wbs.sendChecked([op])} describeError={errorText}
          onClose={(memory) => {
            setLastFind(memory);
            setFind(null);
            focusGrid();
          }} />
      )}
      {dialog?.kind === 'prompt' && <PromptDialog label={dialog.label} initial={dialog.initial} onOk={dialog.onOk} onClose={closeDialog} />}
      {dialog?.kind === 'confirm' && <ConfirmDialog message={dialog.message} onOk={dialog.onOk} onClose={closeDialog} />}
      {dialog?.kind === 'info' && <InfoDialog wb={wb} onClose={closeDialog} />}
      {dialog?.kind === 'history' && <HistoryDialog id={id} onClose={closeDialog} />}
      {dialog?.kind === 'settings' && <SettingsDialog settings={wb.settings} readOnly={readOnly} onSave={saveSettings} onClose={closeDialog} />}
      {dialog?.kind === 'shortcuts' && <ShortcutsDialog onClose={closeDialog} />}
      {dialog?.kind === 'functions' && <FunctionDialog fns={fns} initialFamily={dialog.family} onInsert={insertFunction} onClose={closeDialog} />}
      {dialog?.kind === 'import' && (
        <ImportDialog onClose={closeDialog} onOpen={(res) => { setDialog(null); navigate(`/sheets/${res.workbook.id}`); }} />
      )}
      {dialog?.kind === 'export' && (
        <ExportDialog workbookId={id} sheetId={sheet.id} initialFormat={dialog.format} beforeExport={() => wbs.saved()} onClose={closeDialog}
          onPdf={() => setDialog({ kind: 'print' })}
          onDone={(file) => { setDialog(null); notify(interpolate(s.exportDone, { file })); }} />
      )}
      {dialog?.kind === 'print' && (
        <PrintPreviewDialog workbookId={id} book={wb.name} sheet={sheet} settings={wb.settings} ensure={ensure} getCell={cellOf}
          canSetup={!readOnly} onSetup={() => setDialog({ kind: 'pageSetup' })} onClose={closeDialog} />
      )}
      {dialog?.kind === 'pageSetup' && (
        <PageSetupDialog sheet={sheet} rect={rect} section={dialog.section} save={wbs.sendChecked} onClose={closeDialog} />
      )}
      {dialog?.kind === 'importInto' && (
        <ImportDialog onClose={closeDialog} into={{
          address: a1(rect.r0, rect.c0),
          run: async (file, mode) => {
            const res = await wbs.importInto(file, { mode, sheet: sheet.id, r: rect.r0, c: rect.c0 });
            if (mode === 'sheets' && res.new_sheet) setCur({ sheet: res.new_sheet, sel: single({ r: 0, c: 0 }) });
            return res.report;
          },
        }} />
      )}
      {(dialog?.kind === 'names' || dialog?.kind === 'defineName') && (
        <NameManagerDialog names={wb.names} sheets={sheets} sheetId={sheet.id} defaultRef={selectionRef(sheet.name, rect)} readOnly={readOnly}
          startNew={dialog.kind === 'defineName'} save={wbs.sendChecked} onGo={(to, r) => goToRange(to, toList(r))} onClose={closeDialog} />
      )}
      {dialog?.kind === 'errors' && <ErrorCheckDialog workbookId={id} sheetId={sheet.id} onGo={(r, c) => goToRange(sheet.id, [r, c, r, c])} onClose={closeDialog} />}
      {dialog?.kind === 'special' && <GoToSpecialDialog run={runSpecial} onClose={closeDialog} />}
      {dialog?.kind === 'symbol' && <SymbolDialog onInsert={insertSymbol} onClose={closeDialog} />}
      {dialog?.kind === 'spelling' && (
        <SpellingDialog workbookId={id} sheet={dialog.sheet} sheetName={dialog.name} send={wbs.sendChecked} describeError={errorText}
          onReveal={(r, c) => revealCell(dialog.sheet, r, c)} onClose={closeDialog} />
      )}
      {dialog?.kind === 'accessibility' && (
        <AccessibilityDialog workbookId={id} onClose={closeDialog} onGo={(x) => {
          if (x.r === undefined || x.c === undefined) {
            setDialog(null);
            if (x.sheet !== sheet.id) switchSheet(x.sheet);
            else focusGrid();
            return;
          }
          goToRange(x.sheet, [x.r, x.c, x.r1 ?? x.r, x.c1 ?? x.c]);
          if (x.object && x.sheet === sheet.id) drawings.ctl.select([x.object]);
        }} />
      )}
      {dialog?.kind === 'banding' && dialog.sheet === sheet.id && (
        <AlternatingColorsDialog rect={dialog.rect} rows={rows} cols={cols} has={bandRulesIn(sheet.cond_formats, dialog.rect).length > 0}
          apply={applyBanding} remove={removeBanding} onClose={closeDialog} />
      )}
      {dialog?.kind === 'customViews' && (
        <CustomViewsDialog views={wb.views ?? []} show={showView} add={addView} remove={removeView} onClose={closeDialog} />
      )}
      {dialog?.kind === 'evaluate' && (
        <EvaluateDialog workbookId={id} sheetId={dialog.sheet} sheetName={dialog.name} r={dialog.r} c={dialog.c} describeError={errorText} onClose={closeDialog} />
      )}
      {drawings.panel?.kind === 'format' && (
        <FormatPanel dw={drawings} focus={drawings.panel.focus} onClose={() => {
          drawings.setPanel(null);
          focusGrid();
        }} />
      )}
      {drawings.panel?.kind === 'selection' && (
        <SelectionPane dw={drawings} onClose={() => {
          drawings.setPanel(null);
          focusGrid();
        }} />
      )}
      {chartDialog && (chartDialog.kind !== 'chartType' || typeChart) && (
        <ChartTypeDialog key={chartDialog.kind === 'chartType' ? chartDialog.id : chartDialog.kind} mode={chartDialog.kind === 'chartType' ? 'change' : 'insert'}
          workbookId={id} sheetId={sheet.id} make={makeChart} recommended={chartDialog.kind === 'chartInsert' ? chartDialog.recommended : []}
          initial={chartDialog.kind === 'chartInsert' ? (chartDialog.recommended[0] ?? 'columnClustered') : chartDialog.kind === 'chartPivot' ? 'columnClustered' : variantOf(typeChart!)}
          pivot={chartDialog.kind === 'chartPivot' || !!typeChart?.pivot}
          settings={wb.settings} text={chartText} onClose={closeDialog}
          onOk={(fields) => {
            setDialog(null);
            if ('at' in chartDialog) {
              void drawings.insertChart(fields, chartDialog.at);
            } else if (typeChart) drawings.ctl.commit([{ ...typeChart, ...fields }]);
            focusGrid();
          }} />
      )}
      {dataChart && (
        <SelectDataDialog workbookId={id} sheet={sheet} sheets={sheets} chart={dataChart} settings={wb.settings} text={chartText} onClose={closeDialog}
          onOk={(fields) => {
            setDialog(null);
            drawings.ctl.commit([{ ...dataChart, ...fields }]);
            focusGrid();
          }} />
      )}
      {dialog?.kind === 'shapes' && (
        <ShapeGallery onClose={closeDialog} onPick={(shape) => {
          setDialog(null);
          drawings.ctl.setMode({ kind: 'draw', shape, text: false });
          focusGrid();
        }} />
      )}
      {dialog?.kind === 'icons' && (
        <IconGallery onClose={closeDialog} onPick={(icon, svg) => {
          setDialog(null);
          void drawings.insertIcon(icon, svg);
          focusGrid();
        }} />
      )}
      {pivots.ui}
      {dataTools.ui}
      {ai.ui}
      {slicers.ui(drawings)}
      {watching && (
        <WatchPanel workbookId={id} revision={wb.revision} sheets={sheets} sheetId={sheet.id} rect={rect} settings={wb.settings} readOnly={readOnly}
          send={(ops) => wbs.sendChecked(ops)} onGo={revealCell} notify={notify} describeError={errorText}
          onClose={() => {
            setWatching(false);
            focusGrid();
          }} />
      )}
      {dialog?.kind === 'trace' && (
        <TraceDialog workbookId={id} sheetId={sheet.id} r={target.r} c={target.c} onGo={goToRange} onClose={closeDialog} />
      )}
      {dialog?.kind === 'filter' && dialogFilter && (
        <FilterMenu name={dialog.name} values={dialog.values} criteria={dialogFilter.filter.columns[String(dialog.col)]} dmy={wb.settings.dmy} anchor={dialog.anchor}
          describeError={errorText} onClose={closeDialog}
          apply={async (criteria) => {
            await wbs.sendChecked([filterColumnOp(dialog.sheet, dialog.col, criteria, dialog.table ?? undefined)]);
          }}
          clear={async () => {
            await wbs.sendChecked([filterColumnOp(dialog.sheet, dialog.col, null, dialog.table ?? undefined)]);
          }}
          sort={(descending) => filterSort(dialog.sheet, dialogFilter.filter, dialog.col, descending)} />
      )}
      {dialog?.kind === 'shiftCells' && sheet && (
        <ShiftCellsDialog mode={dialog.mode} initial={dialog.initial} cells={rectLabel(dialog.rect, sheet.row_count, sheet.col_count)}
          onClose={closeDialog} onChoose={(choice) => {
            closeDialog();
            runShift(dialog.sheet, dialog.rect, dialog.mode, choice);
          }} />
      )}
      {dialog?.kind === 'group' && sheet && (
        <GroupDialog mode={dialog.mode} cells={rectLabel(dialog.rect, sheet.row_count, sheet.col_count)} onClose={closeDialog}
          onChoose={(axis) => {
            closeDialog();
            runGroup(dialog.sheet, dialog.rect, dialog.mode, axis);
          }} />
      )}
      {dialog?.kind === 'outlineSettings' && sheet && (
        <OutlineSettingsDialog below={summaryAfter(sheet.outline, 'row')} right={summaryAfter(sheet.outline, 'col')} onClose={closeDialog}
          onSave={(below, right) => {
            closeDialog();
            wbs.sendChecked([{ type: 'outline_settings', sheet: dialog.sheet, below, right }]).then(() => undefined, fail);
          }} />
      )}
      {dialog?.kind === 'subtotals' && sheet && (
        <SubtotalDialog list={rectLabel(dialog.list, sheet.row_count, sheet.col_count)} columns={dialog.columns} initial={dialog.initial}
          onClose={closeDialog} onApply={(spec) => applySubtotals(dialog, spec)} onRemove={() => removeSubtotals(dialog)} />
      )}
      {dialog?.kind === 'sortWarning' && (
        <SortWarningDialog onChoose={(expand) => void chooseSortRange(dialog, expand)} onClose={closeDialog} />
      )}
      {dialog?.kind === 'sort' && (
        <SortDialog region={dialog.region} active={target} describeError={errorText} onClose={closeDialog}
          sort={async (spec) => {
            const res = await wbs.sendChecked([sortOp(dialog.sheet, spec)]);
            notify(sortedText(res, spec));
          }} />
      )}
      {dialog?.kind === 'validation' && (
        <ValidationDialog initial={dialog.initial} cell={a1(dialog.at.r, dialog.at.c)} decimal={wb.settings.decimal} dmy={wb.settings.dmy}
          canApplyAll={!!dialog.same} describeError={errorText} onClose={closeDialog} save={(spec, all) => saveValidation(dialog, spec, all)} />
      )}
      {dialog?.kind === 'validationConfirm' && <ValidationConfirm text={dialog.text} okLabel={dialog.okLabel} onOk={dialog.onOk} onClose={closeDialog} />}
      {dialog?.kind === 'validationAlert' && (
        <ValidationAlert style={dialog.style} title={dialog.title} text={dialog.text} cell={alertCell(dialog.sheet, dialog.r, dialog.c)}
          onCancel={closeDialog} onRetry={() => retryTyping(dialog)}
          onAccept={() => {
            closeDialog();
            if (dialog.all) enterAll(dialog.sheet, dialog.all, { r: dialog.r, c: dialog.c }, dialog.value, 'stop');
            else typeIn(dialog.sheet, { r: dialog.r, c: dialog.c }, dialog.value, 'stop');
          }} />
      )}
      {dialog?.kind === 'validationList' && dialog.sheet === sheet.id && (
        <ValidationList label={interpolate(vt.listLabel, { cell: a1(dialog.r, dialog.c) })} items={dialog.items} truncated={dialog.truncated}
          current={dialog.current} anchor={dialog.anchor} onClose={closeDialog}
          onPick={(item) => {
            closeDialog();
            typeIn(dialog.sheet, { r: dialog.r, c: dialog.c }, item.input, 'all');
          }} />
      )}
      {dialog?.kind === 'totalsList' && dialog.sheet === sheet.id && (
        <ValidationList label={tt.totalsList} items={dialog.items} truncated={false} current={dialog.current} anchor={dialog.anchor} onClose={closeDialog}
          onPick={(item) => {
            closeDialog();
            // «Más funciones…» abre «Insertar función» en la misma celda, como Excel.
            if (item === dialog.more) handlers.insertFunction?.();
            else typeIn(dialog.sheet, { r: dialog.r, c: dialog.c }, item.input, 'all');
          }} />
      )}
      {dialog?.kind === 'cfMenu' && (
        <CondFormatMenu onClose={closeDialog} onManage={() => setDialog({ kind: 'cfManage' })} onClear={cfClear}
          onNewRule={(type) => cfNewRule(type)}
          onQuick={(quick) => {
            const d = cfTarget();
            if (d) setDialog({ kind: 'cfQuick', quick, ...d });
          }}
          onApply={(spec) => {
            const d = cfTarget();
            closeDialog();
            if (d) cfAdd(d, spec).catch(fail);
          }} />
      )}
      {dialog?.kind === 'cfQuick' && (
        <CondQuickDialog kind={dialog.quick} cell={a1(dialog.at.r, dialog.at.c)} describeError={errorText} onClose={closeDialog}
          save={(spec) => cfAdd(dialog, spec)}
          onCustom={(spec) => setDialog({ kind: 'cfRule', mode: 'new', initial: spec, back: false, sheet: dialog.sheet, ranges: dialog.ranges, at: dialog.at })} />
      )}
      {dialog?.kind === 'cfRule' && (
        <CondRuleDialog key={`${dialog.mode}-${dialog.id ?? ''}`} mode={dialog.mode} initial={dialog.initial} cell={a1(dialog.at.r, dialog.at.c)} describeError={errorText}
          onClose={() => (dialog.back ? setDialog({ kind: 'cfManage' }) : closeDialog())}
          save={async (spec) => {
            if (dialog.mode === 'new') await cfAdd(dialog, spec);
            else await wbs.sendChecked([{ type: 'cf_edit', sheet: dialog.sheet, id: dialog.id, at: [dialog.at.r, dialog.at.c], rule: spec }]);
          }} />
      )}
      {dialog?.kind === 'cfManage' && (
        <CondManager rules={cfViews && cfViews.sheet === sheet.id ? cfViews.rules : null} selection={rect} cell={a1(target.r, target.c)} at={[target.r, target.c]}
          sheet={sheet.id} describeError={errorText} onClose={closeDialog} send={(ops) => wbs.sendChecked(ops)}
          onNew={() => cfNewRule('scale', true)}
          onEdit={(rule) => setDialog({ kind: 'cfRule', mode: 'edit', id: rule.id, initial: cfSpecOf(rule), back: true, sheet: sheet.id, ranges: [], at: target })} />
      )}
      {dialog?.kind === 'tableStyles' && <TableStyleGallery table={activeTable ?? null} onPick={pickTableStyle} onClose={closeDialog} />}
      {dialog?.kind === 'cellStyles' && <CellStyleGallery current={activeCell?.s?.cn ?? 'Normal'} settings={wb?.settings} onPick={applyCellStyle} onClose={closeDialog} />}
      {dialog?.kind === 'link' && dialog.sheet === sheet.id && (
        <LinkDialog initial={dialog.draft} sheets={sheets} current={sheet} names={names} describeError={errorText} onClose={closeDialog}
          save={(link, text) => saveLink(dialog, link, text)} remove={() => removeLink(dialog.sheet, dialog.rect)} />
      )}
      {dialog?.kind === 'advanced' && dialog.sheet === sheet.id && (
        <AdvancedFilterDialog sheets={sheets} current={sheet.id} initial={dialog} describeError={errorText} onClose={closeDialog} save={saveAdvanced} />
      )}
      {dialog?.kind === 'createTable' && dialog.sheet === sheet.id && (
        <CreateTableDialog title={dialog.mode === 'insert' ? tt.createTitle : tt.formatTitle} range={dialog.range} header={dialog.header}
          sheetName={sheet.name} rows={rows} cols={cols} describeError={errorText} onClose={closeDialog}
          save={(range, header) => createTable(dialog, range, header)} />
      )}
      {dialog?.kind === 'resizeTable' && dialog.sheet === sheet.id && (() => {
        const table = tablesOf(sheet).find((x) => x.id === dialog.id);
        return table && (
          <ResizeTableDialog range={tableRect(table)} sheetName={sheet.name} rows={rows} cols={cols} describeError={errorText} onClose={closeDialog}
            save={(range) => resizeTable(dialog.sheet, dialog.id, range)} />
        );
      })()}
      {dialog?.kind === 'numberFormat' && (
        <NumberFormatDialog value={activeCell?.v ?? null} current={activeCell?.s?.nf} settings={wb.settings} onApply={(nf) => applyStyle({ nf })} onClose={closeDialog} />
      )}
      {dialog?.kind === 'orientation' && <OrientationDialog current={activeCell?.s} onApply={applyStyle} onClose={closeDialog} />}
    </div>
  );
}

