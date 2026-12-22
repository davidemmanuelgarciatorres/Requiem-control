import { useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react';
import { ChevronDown, ExternalLink, Funnel, Link2Off, Minus, Pencil, Plus } from 'lucide-react';
import { cellText } from './CellText';
import { CfIcon } from './CondIcons';
import { useFormulaAssist } from './FormulaAssist';
import { a1, colLetters, contains, intersects, key } from './model/a1';
import { addArea, currentArea, inAreas, selAreas, stepInAreas, type Pos, type Selection } from './model/areas';
import { autoTextColor, readableOn, SCREEN_PAGE } from './model/color';
import { markedStyle, type CfBarMark, type CfMark } from './model/condformat';
import { hiddenRowsOf } from './model/filter';
import type { FunctionInfo } from './model/formula';
import { formatValue } from './model/numfmt';
import { shownAxis, tableAt, tableLook, tableRect, underTable, type TablePaint } from './model/tables';
import type { Cell, CellStyle, DefinedName, Rect, SheetMeta, WorkbookSettings } from './model/types';
import { axes, HEADER_HEIGHT, HEADER_WIDTH } from './layout';
import { turnedAlign } from './measure';
import { allGroups, maxLevel, spansOf, type OutlineAxis } from './model/outline';
import { OutlineLane, OutlineLevels, type OutlineLabels } from './OutlineGutter';
import { DrawingEditor, DrawingLayer, DrawingZone } from './DrawingLayer';
import { boxOf, type Drawing } from './model/drawings';
import type { DrawingCtl } from './useDrawings';

export type { Pos, Selection } from './model/areas';
/** Edición en curso. `source: 'bar'` = se escribe en la barra de fórmulas (la celda no le quita el foco). */
export type Editing = { value: string; mode: 'enter' | 'edit'; source?: 'cell' | 'bar' } | null;
export type Move = 'down' | 'up' | 'right' | 'left' | 'none';
export type HeaderHit = { axis: 'row' | 'col'; index: number };

/** Lo que dibuja una tabla dinámica en una celda: el «+»/«−» de un elemento que se puede contraer o expandir (su
 * `label` lleva «{name}», que se cambia por el texto de la celda), o la flecha de filtro de un campo (en el área de
 * filtros o en un encabezado). */
export type GridPivotMark = { kind: 'toggle'; collapsed: boolean; label: string } | { kind: 'menu'; active: boolean; label: string };
export type GridPivots = {
  at: (r: number, c: number) => GridPivotMark | undefined;
  /** Tablas dinámicas sin campos: el recuadro que ocupan, con su aviso (como Excel). */
  boxes: { rect: Rect; text: string }[];
  readOnly: boolean;
  onToggle: (r: number, c: number) => void;
  onMenu: (r: number, c: number, anchor: DOMRect) => void;
};

/** El área actual de la selección (con varias áreas, la última que se eligió). */
export const selRect = (s: Selection): Rect => currentArea(s);
/** Un filtro dibujado en la cuadrícula: su rango (la primera fila son los títulos con botón) y qué columnas filtran. */
/** Un filtro de la hoja: `buttons` false (filtro avanzado) no lleva botones en sus títulos. */
export type GridFilter = {
  key: string | null; rect: Rect; active: ReadonlySet<number>; filtering: boolean; readOnly: boolean; label: (c: number, active: boolean) => string;
  buttons?: boolean;
};

/** Un panel de la ventana dividida (Vista → Dividir). `main`: el panel activo, el único que sigue a la celda activa y
 * muestra lo que se escribe y lo que la acompaña (lista, mensaje, vínculo); `colHeads`/`rowHeads`: si lleva los títulos
 * de columnas (los de arriba) y de filas (los de la izquierda); `onScrollPos`: cada vez que se desplaza. */
export type GridPane = { id: string; main: boolean; colHeads: boolean; rowHeads: boolean; onScrollPos: (x: number, y: number) => void };

export type GridProps = Props;

type Props = {
  sheet: SheetMeta;
  settings: WorkbookSettings;
  version: number;
  getCell: (r: number, c: number) => Cell | undefined;
  selection: Selection;
  onSelect: (s: Selection) => void;
  editing: Editing;
  onEdit: (e: Editing) => void;
  onCommit: (move: Move) => void;
  /** Ctrl+Enter: lo escrito va a todas las celdas elegidas (también con varias áreas). */
  onCommitAll?: () => void;
  onViewport: (r: Rect) => void;
  onResize: (axis: 'row' | 'col', index: number, size: number) => void;
  onAutoFit: (axis: 'row' | 'col', index: number) => void;
  onContextMenu: (x: number, y: number, target: 'cell' | 'row' | 'col') => void;
  onKeyCommand: (e: KeyboardEvent<HTMLDivElement>) => boolean;
  /** Un clic en una casilla de la celda (Insertar → Casilla) la marca o la desmarca. */
  onCheck?: (r: number, c: number) => void;
  /** La dirección de una imagen del libro (para las imágenes en celda). */
  imageSrc?: (id: string) => string;
  /** Al soltar el puntero (con la selección final): lo usa el pincel de formato. */
  onPointerUp?: (sel: Selection) => void;
  zoom: number;
  gridlines: boolean;
  headings: boolean;
  readOnly: boolean;
  /** Rango copiado (se marca con línea punteada hasta pegar o pulsar Escape). */
  clipRect?: Rect | null;
  /** Vista «Mostrar fórmulas»: las celdas con fórmula muestran la fórmula en lugar del resultado. */
  showFormulas?: boolean;
  /** Funciones del servidor (sugerencias y sintaxis al escribir una fórmula) e idioma de la interfaz. */
  fns?: FunctionInfo[];
  names?: DefinedName[];
  lang?: 'es' | 'en';
  /** Vista de saltos de página: el área que se imprime y dónde empieza cada página (los manuales, línea continua). */
  pageLines?: { area: Rect; rows: number[]; cols: number[]; manualRows: number[]; manualCols: number[] } | null;
  /** Los filtros de la hoja (el de Datos → Filtrar, `key` null, y el de cada tabla con botones, `key` su identificador):
   * un botón en cada título (abre la ventana de su columna; Alt+↓ desde el título) y los números de fila en color
   * mientras filtran. Quien solo puede ver, ve cuáles columnas filtran pero no las cambia. */
  filters?: readonly GridFilter[];
  /** Cómo se dibujan los estilos de tabla: `screen` sobre la hoja oscura, `paper` (colores exactos) sobre la blanca. */
  paint?: TablePaint;
  onFilterMenu?: (key: string | null, col: number, anchor: DOMRect) => void;
  /** Validación de datos de la celda activa: la flecha de su lista desplegable (`list` es su nombre accesible; null, sin
   * flecha) y su mensaje de entrada. */
  validation?: { list: string | null; tip: { title: string | null; text: string | null } | null } | null;
  onValidationList?: () => void;
  /** Hipervínculo de la celda activa: la tarjeta bajo la celda para abrirlo (una página en otra pestaña o un lugar del
   * libro), modificarlo o quitarlo (`edit`/`remove` null para quien solo puede ver). */
  link?: { label: string; href: string | null; tip: string | null; labels: { card: string; opens: string; edit: string | null; remove: string | null } } | null;
  onLink?: (action: 'follow' | 'edit' | 'remove') => void;
  /** Ctrl+clic en una celda: abre su vínculo, como Excel con «Ctrl+clic para seguir el vínculo». Devuelve si tenía. */
  onLinkClick?: (pos: Pos) => boolean;
  /** «Rodear con un círculo datos no válidos»: las celdas marcadas ([fila, columna]). */
  circles?: readonly (readonly [number, number])[] | null;
  /** Formato condicional de una celda (lo calcula el servidor) y aviso de lo que se ve (para pedirlo). */
  getMark?: (r: number, c: number) => CfMark | undefined;
  onVisible?: (areas: Rect[]) => void;
  /** Esquema de la hoja (Datos → Agrupar): el margen con los botones de nivel y el «−»/«+» de cada grupo. Sin esto (o
   * sin grupos), no hay margen. */
  outline?: { labels: OutlineLabels; readOnly: boolean; onToggle: (axis: OutlineAxis, index: number, level: number, collapse: boolean) => void; onLevel: (axis: OutlineAxis, level: number) => void } | null;
  /** Objetos de dibujo de la hoja (imágenes, formas, íconos…): se dibujan encima de las celdas. */
  drawings?: DrawingCtl | null;
  /** Botones de las tablas dinámicas de la hoja (contraer y expandir, filtrar) y el recuadro de las que no tienen campos. */
  pivots?: GridPivots | null;
  /** Con la ventana dividida, cuál panel es este. Sin esto, la cuadrícula es la única. */
  pane?: GridPane;
  labels: { grid: string; formulaPending: string; checked: string; unchecked: string; suggestions: string; cell: (ref: string, value: string) => string; error: (code: string) => string };
};

const BORDER_W: Record<string, string> = { thin: '1px solid', medium: '2px solid', thick: '3px solid', dashed: '1px dashed', dotted: '1px dotted', double: '3px double' };

function cellCss(s: CellStyle | null, isNumber: boolean, isCenter: boolean, turned = false, paint: TablePaint = 'paper'): CSSProperties {
  // El texto girado o vertical con alineación «General» va a la izquierda o a la derecha según el ángulo (como Excel).
  const ha = s?.ha ?? (turned ? turnedAlign(s) : undefined) ?? (isNumber ? 'right' : isCenter ? 'center' : 'left');
  const css: CSSProperties = {
    justifyContent: ha === 'right' ? 'flex-end' : ha === 'center' ? 'center' : 'flex-start',
    textAlign: ha === 'justify' ? 'justify' : ha,
    alignItems: s?.va === 'top' ? 'flex-start' : s?.va === 'middle' ? 'center' : 'flex-end',
  };
  if (!s) return css;
  if (s.b) css.fontWeight = 700;
  if (s.i) css.fontStyle = 'italic';
  const deco = [s.u ? 'underline' : '', s.s ? 'line-through' : ''].filter(Boolean).join(' ');
  if (deco) css.textDecoration = deco;
  if (s.u === 'double') css.textDecorationStyle = 'double';
  // En la hoja oscura, una letra sin relleno que casi no se leería (el gris azulado de «Título», el negro) se aclara.
  if (s.fc) css.color = paint === 'screen' && !s.bg ? readableOn(s.fc, SCREEN_PAGE) : s.fc;
  else if (s.bg) css.color = autoTextColor(s.bg);
  if (s.bg) css.background = s.bg;
  if (s.ff) css.fontFamily = `'${s.ff}', sans-serif`;
  if (s.fs) css.fontSize = `calc(${s.fs}px * 1.333 * var(--rc-zoom))`;
  if (s.wr) css.whiteSpace = 'pre-wrap';
  if (s.ind) css.paddingLeft = `calc(${4 + s.ind * 12}px * var(--rc-zoom))`;
  for (const [side, prop] of [['bt', 'borderTop'], ['bb', 'borderBottom'], ['bl', 'borderLeft'], ['br', 'borderRight']] as const) {
    const b = s[side];
    if (b) css[prop] = `${BORDER_W[b.s] ?? '1px solid'} ${b.c}`;
  }
  return css;
}

/** Barra de datos del formato condicional: desde el eje (o el borde) hasta el valor; degradada o sólida. */
function DataBar({ bar }: { bar: CfBarMark }) {
  const negative = bar.ax !== undefined && bar.x1 <= bar.ax && bar.x0 < bar.ax;
  const style: CSSProperties = {
    left: `${bar.x0 * 100}%`,
    width: `${Math.max(0, bar.x1 - bar.x0) * 100}%`,
    background: bar.g ? `linear-gradient(to ${negative ? 'left' : 'right'}, ${bar.c}, color-mix(in srgb, ${bar.c} 22%, transparent))` : bar.c,
    borderColor: bar.g ? bar.c : 'transparent',
  };
  return (
    <>
      <span className="rc-cell__bar" style={style} aria-hidden="true" />
      {bar.ax !== undefined && <span className="rc-cell__axis" style={{ left: `${bar.ax * 100}%` }} aria-hidden="true" />}
    </>
  );
}

/** Cuadrícula virtualizada: solo se dibujan las celdas visibles (y unas pocas alrededor). */
export function Grid(p: Props) {
  const { sheet, zoom } = p;
  const bodyRef = useRef<HTMLDivElement>(null); // la cuadrícula (role=grid): se enfoca y se desplaza
  const wrapRef = useRef<HTMLDivElement>(null);
  const [scroll, setScroll] = useState({ x: 0, y: 0 });
  const [view, setView] = useState({ w: 800, h: 500 });
  const [drag, setDrag] = useState<null | { kind: 'cells' | 'rows' | 'cols' }>(null);
  const [resizing, setResizing] = useState<null | { axis: 'row' | 'col'; index: number; start: number; size: number; delta: number }>(null);
  const tap = useRef<{ x: number; y: number; t: number; pos: Pos } | null>(null);
  const lastTap = useRef<{ t: number; pos: Pos } | null>(null);
  const editorRef = useRef<HTMLTextAreaElement>(null);
  const { rows, cols } = useMemo(() => axes(sheet, zoom), [sheet, zoom]);
  // Con la ventana dividida, los títulos de columnas van solo en los paneles de arriba y los de filas en los de la izquierda.
  const pane = p.pane;
  const main = pane?.main ?? true;
  const mainRef = useRef(main);
  useLayoutEffect(() => {
    mainRef.current = main;
  });
  const colHeads = p.headings && (pane?.colHeads ?? true);
  const rowHeads = p.headings && (pane?.rowHeads ?? true);
  const cellId = (k: string) => `cell-${sheet.id}${pane ? `-${pane.id}` : ''}-${k}`;
  const hw = rowHeads ? Math.round(HEADER_WIDTH * Math.max(1, zoom)) : 0;
  const hh = colHeads ? Math.round(HEADER_HEIGHT * zoom) : 0;
  const fr = Math.min(sheet.frozen_rows, sheet.row_count);
  const fc = Math.min(sheet.frozen_cols, sheet.col_count);
  const frozenH = rows.start(fr);
  const frozenW = cols.start(fc);
  const sel = selRect(p.selection);
  // Con una selección múltiple (Ctrl+clic o «Ir a especial»), todas sus áreas; la actual va al final.
  const areas = selAreas(p.selection);
  const many = areas.length > 1;
  const settings = p.settings;
  // El margen del esquema: un carril por nivel (y uno más para los botones de nivel), fuera de los títulos.
  const rowGroups = useMemo(() => allGroups(sheet.outline, 'row', sheet.row_count), [sheet.outline, sheet.row_count]);
  const colGroups = useMemo(() => allGroups(sheet.outline, 'col', sheet.col_count), [sheet.outline, sheet.col_count]);
  const rowLv = p.outline && (pane?.rowHeads ?? true) ? maxLevel(spansOf(sheet.outline, 'row')) : 0;
  const colLv = p.outline && (pane?.colHeads ?? true) ? maxLevel(spansOf(sheet.outline, 'col')) : 0;
  const slot = Math.max(12, Math.round(16 * zoom));
  const ow = rowLv ? slot * (rowLv + 1) + 2 : 0;
  const oh = colLv ? slot * (colLv + 1) + 2 : 0;
  const bandH = rowLv ? Math.max(hh, slot) : hh; // la franja de los títulos de columna (ahí van los botones de nivel de filas)
  const bandW = colLv ? Math.max(hw, slot) : hw;

  useLayoutEffect(() => {
    const el = bodyRef.current;
    if (!el) return;
    const update = () => setView({ w: el.clientWidth, h: el.clientHeight });
    update();
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(update) : null;
    ro?.observe(el);
    return () => ro?.disconnect();
  }, []);

  // Celdas visibles (más un margen para que el desplazamiento se vea continuo).
  const r0 = Math.max(fr, rows.at(scroll.y + frozenH) - 2);
  const r1 = Math.min(sheet.row_count - 1, rows.at(scroll.y + view.h) + 4);
  const c0 = Math.max(fc, cols.at(scroll.x + frozenW) - 1);
  const c1 = Math.min(sheet.col_count - 1, cols.at(scroll.x + view.w) + 2);
  // Las áreas que se ven (en cualquier panel): se dibujan y marcan solo esas.
  const shownAreas = many ? areas.filter((x) => intersects(x, { r0: fr ? 0 : r0, c0: fc ? 0 : c0, r1, c1 })) : areas;
  const { onViewport } = p;
  useEffect(() => {
    onViewport({ r0: 0, c0: 0, r1: Math.max(r1, fr), c1: Math.max(c1, fc) });
    if (r0 > 0 || c0 > 0) onViewport({ r0, c0, r1, c1 });
  }, [onViewport, r0, r1, c0, c1, fr, fc, sheet.id]);
  // Lo que se ve exactamente: la zona principal y las filas o columnas inmovilizadas (el formato condicional se pide así).
  const { onVisible } = p;
  useEffect(() => {
    if (!onVisible) return;
    const out: Rect[] = [{ r0, c0, r1, c1 }];
    if (fr > 0) out.push({ r0: 0, c0, r1: fr - 1, c1 });
    if (fc > 0) out.push({ r0, c0: 0, r1, c1: fc - 1 });
    if (fr > 0 && fc > 0) out.push({ r0: 0, c0: 0, r1: fr - 1, c1: fc - 1 });
    onVisible(out.filter((a) => a.r0 <= a.r1 && a.c0 <= a.c1));
  }, [onVisible, r0, r1, c0, c1, fr, fc, sheet.id]);

  // Mantiene la celda activa a la vista.
  const { active } = p.selection;
  useEffect(() => {
    const el = bodyRef.current;
    // Con la ventana dividida, solo el panel activo (los otros se quedan donde están, como en Excel).
    if (!el || !mainRef.current) return;
    if (active.r >= fr) {
      const top = rows.start(active.r) - frozenH;
      const bottom = rows.start(active.r + 1);
      if (top < el.scrollTop) el.scrollTop = top;
      else if (bottom > el.scrollTop + el.clientHeight) el.scrollTop = bottom - el.clientHeight;
    }
    if (active.c >= fc) {
      const left = cols.start(active.c) - frozenW;
      const right = cols.start(active.c + 1);
      if (left < el.scrollLeft) el.scrollLeft = left;
      else if (right > el.scrollLeft + el.clientWidth) el.scrollLeft = right - el.clientWidth;
    }
  }, [active.r, active.c, rows, cols, fr, fc, frozenH, frozenW]);

  // Las celdas combinadas que tocan lo visible.
  const merges = useMemo(() => {
    const anchors = new Map<string, Rect>();
    const covered = new Set<string>();
    const area = { r0: 0, c0: 0, r1, c1 };
    for (const m of sheet.merges) {
      const rect = { r0: m[0], c0: m[1], r1: m[2], c1: m[3] };
      if (!intersects(rect, area)) continue;
      anchors.set(key(rect.r0, rect.c0), rect);
      for (let r = rect.r0; r <= Math.min(rect.r1, r1); r++) for (let c = rect.c0; c <= Math.min(rect.c1, c1); c++) if (r !== rect.r0 || c !== rect.c0) covered.add(key(r, c));
    }
    return { anchors, covered };
  }, [sheet.merges, r1, c1]);

  // Las tablas que tocan lo que se dibuja y las filas y columnas que se ven (las bandas de una tabla alternan entre
  // las que se ven, como en Excel al filtrar).
  const tables = useMemo(() => (sheet.tables ?? []).filter((t) => intersects(tableRect(t), { r0: 0, c0: 0, r1, c1 })), [sheet.tables, r1, c1]);
  const paint = p.paint ?? 'screen';
  const showing = useMemo(() => ({ rows: shownAxis(hiddenRowsOf(sheet)), cols: shownAxis(sheet.hidden_cols), paint }), [sheet, paint]);
  /** El estilo de la tabla de la celda, debajo del formato propio de la celda. */
  const ownStyle = (r: number, c: number, s: CellStyle | null): CellStyle | null => {
    const table = tables.length ? tableAt(tables, r, c) : undefined;
    return table ? underTable(tableLook(table, r, c, showing), s) : s;
  };

  const mergeAt = (pos: Pos): Rect | undefined => {
    for (const m of sheet.merges) if (pos.r >= m[0] && pos.r <= m[2] && pos.c >= m[1] && pos.c <= m[3]) return { r0: m[0], c0: m[1], r1: m[2], c1: m[3] };
    return undefined;
  };

  /** Zona de la hoja: inmovilizada arriba/izquierda o la principal (cada celda tiene su id solo en la suya). */
  const regionOf = (r: number, c: number) => `${r < fr ? 't' : 'b'}${c < fc ? 'l' : 'r'}`;

  // La fila de títulos de cada filtro (para saber rápido si una celda lleva botón).
  const filterHeads = useMemo(() => {
    const out = new Map<number, GridFilter[]>();
    for (const f of p.filters ?? []) if (f.buttons !== false) out.set(f.rect.r0, [...(out.get(f.rect.r0) ?? []), f]);
    return out;
  }, [p.filters]);
  /** El filtro cuyo título es la celda (o undefined). */
  const filterHeadAt = (r: number, c: number): GridFilter | undefined => filterHeads.get(r)?.find((f) => c >= f.rect.c0 && c <= f.rect.c1);

  const filterButton = (f: GridFilter, c: number): ReactNode => {
    const on = f.active.has(c);
    const Icon = on ? Funnel : ChevronDown;
    const label = f.label(c, on);
    if (f.readOnly) {
      return <span className={`rc-cell__filter is-static${on ? ' is-active' : ''}`} role="img" aria-label={label} title={label}><Icon size={11} aria-hidden="true" /></span>;
    }
    return (
      <button type="button" className={`rc-cell__filter${on ? ' is-active' : ''}`} tabIndex={-1} aria-haspopup="dialog" aria-label={label} title={label}
        onPointerDown={(e) => e.stopPropagation()} onDoubleClick={(e) => e.stopPropagation()}
        onClick={(e) => {
          e.stopPropagation();
          // La ventana se alinea con el título de la columna (la celda que tiene el botón), como Excel.
          p.onFilterMenu?.(f.key, c, (e.currentTarget.parentElement ?? e.currentTarget).getBoundingClientRect());
        }}>
        <Icon size={11} aria-hidden="true" />
      </button>
    );
  };

  /** El «+»/«−» de un elemento de una tabla dinámica (quien solo puede ver, ve el símbolo sin botón). */
  const pivotToggle = (m: Extract<GridPivotMark, { kind: 'toggle' }>, r: number, c: number, ind: number, text: string): ReactNode => {
    const Icon = m.collapsed ? Plus : Minus;
    const label = m.label.replace('{name}', text);
    const style = { left: `calc(${2 + ind * 12}px * var(--rc-zoom))` };
    if (p.pivots?.readOnly) return <span className="rc-cell__toggle is-static" style={style} role="img" aria-label={label} title={label}><Icon size={10} aria-hidden="true" /></span>;
    return (
      <button type="button" className="rc-cell__toggle" style={style} tabIndex={-1} aria-label={label} title={label} aria-expanded={!m.collapsed}
        onPointerDown={(e) => e.stopPropagation()} onDoubleClick={(e) => e.stopPropagation()}
        onClick={(e) => {
          e.stopPropagation();
          p.pivots?.onToggle(r, c);
        }}>
        <Icon size={10} aria-hidden="true" />
      </button>
    );
  };
  /** La flecha de filtro de un campo de una tabla dinámica. */
  const pivotMenu = (m: Extract<GridPivotMark, { kind: 'menu' }>, r: number, c: number): ReactNode => {
    const Icon = m.active ? Funnel : ChevronDown;
    if (p.pivots?.readOnly) {
      return <span className={`rc-cell__filter is-static${m.active ? ' is-active' : ''}`} role="img" aria-label={m.label} title={m.label}><Icon size={11} aria-hidden="true" /></span>;
    }
    return (
      <button type="button" className={`rc-cell__filter${m.active ? ' is-active' : ''}`} tabIndex={-1} aria-haspopup="dialog" aria-label={m.label} title={m.label}
        onPointerDown={(e) => e.stopPropagation()} onDoubleClick={(e) => e.stopPropagation()}
        onClick={(e) => {
          e.stopPropagation();
          p.pivots?.onMenu(r, c, (e.currentTarget.parentElement ?? e.currentTarget).getBoundingClientRect());
        }}>
        <Icon size={11} aria-hidden="true" />
      </button>
    );
  };
  /** El recuadro de las tablas dinámicas sin campos que caen en una zona de la hoja. */
  function pivotBoxes(rr0: number, rr1: number, cc0: number, cc1: number, ox: number, oy: number): ReactNode {
    return (p.pivots?.boxes ?? []).filter(({ rect: b }) => b.r1 >= rr0 && b.r0 <= rr1 && b.c1 >= cc0 && b.c0 <= cc1).map(({ rect: b, text }) => (
      <div key={`pv${b.r0}:${b.c0}`} className="rc-grid-pivotbox" aria-hidden="true"
        style={{ left: cols.start(b.c0) - ox, top: rows.start(b.r0) - oy, width: cols.start(b.c1 + 1) - cols.start(b.c0), height: rows.start(b.r1 + 1) - rows.start(b.r0) }}>
        <span>{text}</span>
      </div>
    ));
  }

  const circled = useMemo(() => new Set((p.circles ?? []).map(([r, c]) => key(r, c))), [p.circles]);
  /** Los círculos de «Rodear con un círculo datos no válidos» que caen en una zona de la hoja. */
  function circleMarks(rr0: number, rr1: number, cc0: number, cc1: number, ox: number, oy: number): ReactNode {
    if (!p.circles?.length) return null;
    const out: ReactNode[] = [];
    for (const [r, c] of p.circles) {
      if (r < rr0 || r > rr1 || c < cc0 || c > cc1) continue;
      const m = mergeAt({ r, c }) ?? { r0: r, c0: c, r1: r, c1: c };
      const w = cols.start(m.c1 + 1) - cols.start(m.c0);
      const h = rows.start(m.r1 + 1) - rows.start(m.r0);
      if (!w || !h) continue;
      out.push(<div key={key(r, c)} className="rc-grid-circle" aria-hidden="true" style={{ left: cols.start(m.c0) - ox - 4, top: rows.start(m.r0) - oy - 3, width: w + 8, height: h + 6 }} />);
    }
    return out;
  }

  function renderCell(r: number, c: number, ox: number, oy: number, withId = true): ReactNode {
    const k = key(r, c);
    if (merges.covered.has(k)) return null;
    const w = cols.size(c);
    const h = rows.size(r);
    if (!w || !h) return null;
    const merge = merges.anchors.get(k);
    const width = merge ? cols.start(merge.c1 + 1) - cols.start(c) : w;
    const height = merge ? rows.start(merge.r1 + 1) - rows.start(r) : h;
    const cell = p.getCell(r, c);
    // El formato condicional se suma al de la celda (lo de la regla gana) y puede cambiar el formato de número.
    const mark = p.getMark?.(r, c);
    const st = markedStyle(ownStyle(r, c, cell?.s ?? null), mark?.s);
    const formula = !!cell?.i && cell.i.startsWith('=');
    const pending = formula && cell?.v === null;
    const asFormula = formula && !!p.showFormulas;
    const error = cell?.v?.t === 'e' && !asFormula ? cell.v.v : null;
    const full = asFormula || pending ? (cell?.i ?? '') : cell?.v ? formatValue(cell.v, st?.nf, settings) : cell?.i ?? '';
    // «Mostrar solo la barra» o «Mostrar icono únicamente».
    const text = mark?.hide && !asFormula && !pending ? '' : full;
    const icon = !asFormula ? mark?.icon : undefined;
    const bar = !asFormula ? mark?.bar : undefined;
    const isNumber = !asFormula && (cell?.v?.t === 'n' || (!cell?.v && !!cell?.i && /^[-+$(]?\d/.test(cell.i)));
    const isCenter = cell?.v?.t === 'b' || cell?.v?.t === 'e';
    // Casilla: VERDADERO marcada, FALSO o vacía sin marcar (otro valor se ve como siempre, como en Excel).
    const check = st?.cb && !asFormula && !pending && (!cell?.v || cell.v.t === 'b') ? cell?.v?.t === 'b' && cell.v.v === true : null;
    const picture = st?.im && !asFormula && p.imageSrc ? st.im : null;
    const head = filterHeadAt(r, c);
    const pm = p.pivots?.at(r, c);
    const pvMenu = !head && pm?.kind === 'menu' ? pm : undefined;
    const pvToggle = pm?.kind === 'toggle' ? pm : undefined;
    const filterHead = !!head || !!pvMenu;
    // Girado, vertical o reducido hasta ajustar: no invade las celdas vecinas (en «Mostrar fórmulas» se ve normal).
    const layout = asFormula ? null : st;
    const turned = !!(layout?.rot || layout?.vt);
    let spill = 0;
    if (text && !filterHead && !pvToggle && !icon && !bar && !st?.wr && !turned && !layout?.sh && !isNumber && !merge && (st?.ha ?? 'left') === 'left') {
      for (let cc = c + 1; cc <= Math.min(sheet.col_count - 1, c + 12); cc++) {
        const n = p.getCell(r, cc);
        if (n?.i || merges.covered.has(key(r, cc)) || merges.anchors.has(key(r, cc))) break;
        spill += cols.size(cc);
      }
    }
    const style: CSSProperties = {
      left: cols.start(c) - ox, top: rows.start(r) - oy, width, height,
      ...cellCss(st, isNumber, isCenter, turned, paint),
      ...(spill ? { overflow: 'visible', zIndex: 1 } : null),
      // El «+»/«−» de una tabla dinámica va antes del texto (después de su sangría).
      ...(pvToggle ? { paddingLeft: `calc(${20 + (st?.ind ?? 0) * 12}px * var(--rc-zoom))` } : null),
    };
    return (
      <div key={k} id={withId ? cellId(k) : undefined} role="gridcell" aria-rowindex={r + 1} aria-colindex={c + 1}
        aria-selected={many ? inAreas(shownAreas, r, c) : contains(sel, r, c)} aria-invalid={circled.has(k) || undefined} className={`rc-cell${pending ? ' is-pending' : ''}${error ? ' is-error' : ''}${asFormula ? ' is-formula' : ''}${merge ? ' is-merged' : ''}${filterHead ? ' has-filter' : ''}${icon ? ' has-icon' : ''}`}
        style={style} title={pending ? p.labels.formulaPending : error ? p.labels.error(error) : undefined}>
        {bar && <DataBar bar={bar} />}
        {icon && <CfIcon className="rc-cell__icon" set={icon.set} i={icon.i} />}
        {picture && <img className="rc-cell__image" src={p.imageSrc!(picture.id)} alt={picture.alt ?? ''} draggable={false} />}
        {check !== null ? (
          <span className={`rc-cell__check${check ? ' is-checked' : ''}`} onClick={p.onCheck ? (e) => { e.stopPropagation(); p.onCheck!(r, c); } : undefined}>
            <svg viewBox="0 0 16 16" aria-hidden="true"><rect x="1.5" y="1.5" width="13" height="13" rx="2.5" />{check && <path d="M4.2 8.3l2.5 2.5 5-5.2" />}</svg>
            <span className="sr-only">{check ? p.labels.checked : p.labels.unchecked}</span>
          </span>
        ) : text && cellText(text, layout, {
          className: 'rc-cell__text', zoom,
          room: { w: width - (icon ? 20 * zoom : st?.ind ? (4 + st.ind * 12) * zoom : 4) - (pvToggle ? 16 * zoom : 0) - (filterHead ? 22 * zoom : 4) - 1, h: height - 4 },
          style: spill ? { maxWidth: width + spill, position: 'absolute', left: 4, whiteSpace: 'pre' } : undefined,
        })}
        {head && filterButton(head, c)}
        {pvMenu && pivotMenu(pvMenu, r, c)}
        {pvToggle && pivotToggle(pvToggle, r, c, st?.ind ?? 0, full)}
      </div>
    );
  }

  function renderBlock(rr0: number, rr1: number, cc0: number, cc1: number, ox: number, oy: number) {
    const out: ReactNode[] = [];
    // Celdas combinadas que empiezan antes del bloque pero se ven dentro de él.
    const carried: ReactNode[] = [];
    for (const m of merges.anchors.values()) {
      if ((m.r0 < rr0 || m.c0 < cc0) && m.r1 >= rr0 && m.c1 >= cc0 && m.r0 <= rr1 && m.c0 <= cc1) {
        carried.push(renderCell(m.r0, m.c0, ox, oy, regionOf(m.r0, m.c0) === regionOf(rr0, cc0)));
      }
    }
    if (carried.some(Boolean)) out.push(<div key="carried" role="row" className="rc-grid-row">{carried}</div>);
    for (let r = rr0; r <= rr1; r++) {
      if (!rows.size(r)) continue;
      const cells: ReactNode[] = [];
      for (let c = cc0; c <= cc1; c++) cells.push(renderCell(r, c, ox, oy));
      if (cells.some(Boolean)) out.push(<div key={r} role="row" aria-rowindex={r + 1} className="rc-grid-row">{cells}</div>);
    }
    return out;
  }

  function selectionBox(ox: number, oy: number, pane: Rect): ReactNode {
    const left = cols.start(sel.c0) - ox;
    const top = rows.start(sel.r0) - oy;
    const width = cols.start(sel.c1 + 1) - cols.start(sel.c0);
    const height = rows.start(sel.r1 + 1) - rows.start(sel.r0);
    const m = mergeAt(active) ?? { r0: active.r, c0: active.c, r1: active.r, c1: active.c };
    const clip = p.clipRect;
    return (
      <>
        {clip && (
          <div className="rc-sel rc-sel--clip" aria-hidden="true" style={{
            left: cols.start(clip.c0) - ox, top: rows.start(clip.r0) - oy,
            width: cols.start(clip.c1 + 1) - cols.start(clip.c0), height: rows.start(clip.r1 + 1) - rows.start(clip.r0),
          }} />
        )}
        {many && shownAreas.slice(0, -1).filter((x) => intersects(x, pane)).map((x, i) => (
          <div key={`a${i}`} className="rc-sel rc-sel--area" aria-hidden="true" style={{
            left: cols.start(x.c0) - ox, top: rows.start(x.r0) - oy,
            width: cols.start(x.c1 + 1) - cols.start(x.c0), height: rows.start(x.r1 + 1) - rows.start(x.r0),
          }} />
        ))}
        <div className={`rc-sel${many ? ' rc-sel--area' : ''}`} style={{ left, top, width, height }} aria-hidden="true" />
        <div className="rc-sel__active" aria-hidden="true" style={{
          left: cols.start(m.c0) - ox, top: rows.start(m.r0) - oy,
          width: cols.start(m.c1 + 1) - cols.start(m.c0), height: rows.start(m.r1 + 1) - rows.start(m.r0),
        }} />
      </>
    );
  }

  // ---- puntero

  const hitCell = (clientX: number, clientY: number): Pos => {
    const rect = bodyRef.current!.getBoundingClientRect();
    const x = clientX - rect.left;
    const y = clientY - rect.top;
    const c = x < frozenW ? cols.at(x) : cols.at(x + scroll.x);
    const r = y < frozenH ? rows.at(y) : rows.at(y + scroll.y);
    return { r, c };
  };

  /** `extend` (Mayús): el área actual llega hasta `pos`. `add` (Ctrl): lo elegido sigue y empieza un área nueva. */
  const selectTo = (pos: Pos, extend: boolean, add = false): Selection => {
    const m = extend ? undefined : mergeAt(pos);
    const next = extend
      ? { ...p.selection, focus: pos }
      : add ? addArea(p.selection, m ? { r: m.r0, c: m.c0 } : pos, m)
      : m ? { active: { r: m.r0, c: m.c0 }, anchor: { r: m.r0, c: m.c0 }, focus: { r: m.r1, c: m.c1 } } : { active: pos, anchor: pos, focus: pos };
    p.onSelect(next);
    return next;
  };

  const onBodyPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    // Un clic en una celda deja de elegir los objetos (el clic en un objeto no llega hasta aquí).
    if (p.drawings?.selected.size) p.drawings.select([]);
    if (e.button === 2) {
      const pos = hitCell(e.clientX, e.clientY);
      if (!inAreas(areas, pos.r, pos.c)) selectTo(pos, false);
      return;
    }
    if (p.editing) p.onCommit('none');
    bodyRef.current?.focus({ preventScroll: true });
    const pos = hitCell(e.clientX, e.clientY);
    // Ctrl+clic sigue el vínculo de la celda: primero se selecciona, así el lugar del libro al que lleva queda al final.
    // En una celda sin vínculo, Ctrl+clic (o Ctrl+arrastrar) agrega un área a la selección, como Excel.
    const add = (e.ctrlKey || e.metaKey) && !e.shiftKey;
    if (add && p.onLinkClick) {
      selectTo(pos, false);
      if (p.onLinkClick(pos)) return;
    }
    if (e.pointerType === 'touch') {
      tap.current = { x: e.clientX, y: e.clientY, t: e.timeStamp, pos };
      return;
    }
    selectTo(pos, e.shiftKey, add);
    (e.target as Element).setPointerCapture?.(e.pointerId);
    setDrag({ kind: 'cells' });
  };

  const onBodyPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    if (drag?.kind !== 'cells') return;
    p.onSelect({ ...p.selection, focus: hitCell(e.clientX, e.clientY) });
  };

  const onBodyPointerUp = (e: PointerEvent<HTMLDivElement>) => {
    if (tap.current && e.pointerType === 'touch') {
      const t = tap.current;
      tap.current = null;
      if (Math.abs(e.clientX - t.x) < 8 && Math.abs(e.clientY - t.y) < 8) {
        const prev = lastTap.current;
        if (prev && e.timeStamp - prev.t < 350 && prev.pos.r === t.pos.r && prev.pos.c === t.pos.c && !p.readOnly) {
          p.onEdit({ value: p.getCell(t.pos.r, t.pos.c)?.i ?? '', mode: 'edit' });
        } else p.onPointerUp?.(selectTo(t.pos, false));
        lastTap.current = { t: e.timeStamp, pos: t.pos };
      }
    }
    if (drag) {
      setDrag(null);
      p.onPointerUp?.(p.selection);
    }
  };

  const onDoubleClick = (e: React.MouseEvent) => {
    if (p.readOnly) return;
    const pos = hitCell(e.clientX, e.clientY);
    selectTo(pos, false);
    const m = mergeAt(pos);
    const at = m ? { r: m.r0, c: m.c0 } : pos;
    p.onEdit({ value: p.getCell(at.r, at.c)?.i ?? '', mode: 'edit' });
  };

  // ---- encabezados

  const headerIndex = (axis: 'row' | 'col', client: number) => {
    const rect = bodyRef.current!.getBoundingClientRect();
    if (axis === 'col') {
      const x = client - rect.left;
      return x < frozenW ? cols.at(x) : cols.at(x + scroll.x);
    }
    const y = client - rect.top;
    return y < frozenH ? rows.at(y) : rows.at(y + scroll.y);
  };

  /** Elegir columnas o filas completas. `extend`: el área actual llega hasta `index` (las demás áreas siguen); `add`
   * (Ctrl+clic): la columna o fila se agrega a lo elegido. */
  const selectHeader = (axis: 'row' | 'col', index: number, extend: boolean, add = false) => {
    const last = { r: sheet.row_count - 1, c: sheet.col_count - 1 };
    const kept = extend && p.selection.extra?.length ? { extra: p.selection.extra } : {};
    if (add) {
      const at = axis === 'col' ? { r: 0, c: index } : { r: index, c: 0 };
      const line = axis === 'col' ? { r0: 0, c0: index, r1: last.r, c1: index } : { r0: index, c0: 0, r1: index, c1: last.c };
      p.onSelect(addArea(p.selection, at, line));
    } else if (axis === 'col') {
      const anchor = extend ? p.selection.anchor : { r: 0, c: index };
      p.onSelect({ active: extend ? p.selection.active : { r: 0, c: index }, anchor: { r: 0, c: anchor.c }, focus: { r: last.r, c: index }, ...kept });
    } else {
      const anchor = extend ? p.selection.anchor : { r: index, c: 0 };
      p.onSelect({ active: extend ? p.selection.active : { r: index, c: 0 }, anchor: { r: anchor.r, c: 0 }, focus: { r: index, c: last.c }, ...kept });
    }
  };

  const onHeaderPointerDown = (axis: 'row' | 'col', e: PointerEvent<HTMLDivElement>) => {
    const target = e.target as HTMLElement;
    const handle = target.dataset.resize;
    if (handle !== undefined && !p.readOnly) {
      const index = Number(handle);
      e.preventDefault();
      (e.target as Element).setPointerCapture?.(e.pointerId);
      const size = axis === 'col' ? cols.size(index) : rows.size(index);
      setResizing({ axis, index, start: axis === 'col' ? e.clientX : e.clientY, size, delta: 0 });
      return;
    }
    if (e.button === 2) return;
    bodyRef.current?.focus({ preventScroll: true });
    const index = headerIndex(axis, axis === 'col' ? e.clientX : e.clientY);
    selectHeader(axis, index, e.shiftKey, (e.ctrlKey || e.metaKey) && !e.shiftKey);
    (e.target as Element).setPointerCapture?.(e.pointerId);
    setDrag({ kind: axis === 'col' ? 'cols' : 'rows' });
  };

  const onHeaderPointerMove = (axis: 'row' | 'col', e: PointerEvent<HTMLDivElement>) => {
    if (resizing && resizing.axis === axis) {
      setResizing({ ...resizing, delta: (axis === 'col' ? e.clientX : e.clientY) - resizing.start });
      return;
    }
    if ((drag?.kind === 'cols' && axis === 'col') || (drag?.kind === 'rows' && axis === 'row')) {
      selectHeader(axis, headerIndex(axis, axis === 'col' ? e.clientX : e.clientY), true);
    }
  };

  const onHeaderPointerUp = () => {
    if (resizing) {
      const min = resizing.axis === 'col' ? 16 : 8;
      const size = Math.max(min, Math.round((resizing.size + resizing.delta) / zoom));
      if (resizing.delta !== 0) p.onResize(resizing.axis, resizing.index, size);
      setResizing(null);
    }
    if (drag) setDrag(null);
  };

  const onHeaderDoubleClick = (axis: 'row' | 'col', e: React.MouseEvent) => {
    const handle = (e.target as HTMLElement).dataset.resize;
    if (handle !== undefined && !p.readOnly) p.onAutoFit(axis, Number(handle));
  };

  // ---- teclado

  const move = (dr: number, dc: number, extend: boolean, jump = false) => {
    const from = extend ? p.selection.focus : active;
    let r = from.r;
    let c = from.c;
    if (jump) {
      // Ctrl + flecha: hasta el borde de los datos (con lo que está cargado) o hasta el final de la hoja.
      const filled = (rr: number, cc: number) => !!p.getCell(rr, cc)?.i;
      const startFilled = filled(r, c);
      let nr = r + dr;
      let nc = c + dc;
      if (startFilled && nr >= 0 && nc >= 0 && nr < sheet.row_count && nc < sheet.col_count && filled(nr, nc)) {
        while (nr + dr >= 0 && nc + dc >= 0 && nr + dr < sheet.row_count && nc + dc < sheet.col_count && filled(nr + dr, nc + dc)) {
          nr += dr;
          nc += dc;
        }
      } else {
        while (nr >= 0 && nc >= 0 && nr < sheet.row_count && nc < sheet.col_count && !filled(nr, nc)) {
          nr += dr;
          nc += dc;
        }
      }
      r = Math.max(0, Math.min(sheet.row_count - 1, nr));
      c = Math.max(0, Math.min(sheet.col_count - 1, nc));
    } else {
      if (dr) r = rows.step(r, dr > 0 ? 1 : -1);
      if (dc) c = cols.step(c, dc > 0 ? 1 : -1);
      const m = !extend ? mergeAt(active) : undefined;
      if (m && dr > 0) r = rows.step(m.r1, 1);
      if (m && dc > 0) c = cols.step(m.c1, 1);
    }
    const pos = { r, c };
    if (extend) p.onSelect({ ...p.selection, focus: pos });
    else selectTo(pos, false);
  };

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (p.editing) return;
    // Con objetos elegidos (o en «Seleccionar objetos» o al dibujar una forma), las teclas son para ellos.
    const dw = p.drawings;
    if (dw && (dw.selected.size || dw.mode) && dw.onKey(e)) {
      e.preventDefault();
      return;
    }
    const f = e.altKey && e.key === 'ArrowDown' ? filterHeadAt(active.r, active.c) : undefined;
    if (f && !f.readOnly) {
      // Como Excel: Alt+↓ en un título abre la ventana de filtro de esa columna.
      e.preventDefault();
      const head = document.getElementById(cellId(key(active.r, active.c)));
      p.onFilterMenu?.(f.key, active.c, (head ?? bodyRef.current!).getBoundingClientRect());
      return;
    }
    const pm = e.altKey && e.key === 'ArrowDown' && !p.pivots?.readOnly ? p.pivots?.at(active.r, active.c) : undefined;
    if (pm?.kind === 'menu') {
      // Igual en los campos de una tabla dinámica: Alt+↓ abre su filtro.
      e.preventDefault();
      const head = document.getElementById(cellId(key(active.r, active.c)));
      p.pivots?.onMenu(active.r, active.c, (head ?? bodyRef.current!).getBoundingClientRect());
      return;
    }
    if (p.onKeyCommand(e)) {
      e.preventDefault();
      return;
    }
    const ctrl = e.ctrlKey || e.metaKey;
    const page = Math.max(1, Math.floor(view.h / Math.max(1, rows.size(active.r) || 24)) - 1);
    const keys: Record<string, () => void> = {
      ArrowDown: () => move(1, 0, e.shiftKey, ctrl),
      ArrowUp: () => move(-1, 0, e.shiftKey, ctrl),
      ArrowRight: () => move(0, 1, e.shiftKey, ctrl),
      ArrowLeft: () => move(0, -1, e.shiftKey, ctrl),
      PageDown: () => move(page, 0, e.shiftKey),
      PageUp: () => move(-page, 0, e.shiftKey),
      Home: () => selectTo(ctrl ? { r: 0, c: 0 } : { r: active.r, c: 0 }, e.shiftKey),
      Enter: () => {
        // Dentro de lo elegido (un rango o varias áreas), Enter recorre sus celdas sin perder la selección.
        const next = stepInAreas(p.selection, e.shiftKey);
        if (next) p.onSelect(next);
        else move(e.shiftKey ? -1 : 1, 0, false);
      },
      Tab: () => move(0, e.shiftKey ? -1 : 1, false),
      F2: () => !p.readOnly && p.onEdit({ value: p.getCell(active.r, active.c)?.i ?? '', mode: 'edit' }),
    };
    const fn = keys[e.key];
    if (fn) {
      e.preventDefault();
      fn();
      return;
    }
    if (!ctrl && !e.altKey && e.key.length === 1 && !p.readOnly) {
      e.preventDefault();
      p.onEdit({ value: e.key, mode: 'enter' });
    }
  };

  const isEditing = !!p.editing;
  const fromBar = p.editing?.source === 'bar';
  const wasEditing = useRef(false);
  useEffect(() => {
    if (isEditing && !fromBar && editorRef.current && document.activeElement !== editorRef.current) {
      const el = editorRef.current;
      el.focus({ preventScroll: true });
      el.setSelectionRange(el.value.length, el.value.length);
    }
    // Al terminar de escribir en la celda (Enter, Tab…) el cuadro de edición desaparece y el foco quedaría en la página:
    // vuelve a la cuadrícula para seguir escribiendo en la celda siguiente. Si el foco ya está en otro control, se respeta.
    const lost = document.activeElement === document.body || document.activeElement === null;
    if (!isEditing && (wrapRef.current?.contains(document.activeElement) || (wasEditing.current && lost))) bodyRef.current?.focus({ preventScroll: true });
    wasEditing.current = isEditing;
  }, [isEditing, fromBar]);

  // Texto que llega sin tecla (dictado por voz, teclados en pantalla, métodos de entrada): empieza a editar la celda con
  // ese texto, como al teclear. Sin esto el navegador lo mandaría al último cuadro de texto enfocado (el cuadro de nombre),
  // también con la hoja en solo lectura.
  const { editing: editingNow, readOnly: readOnlyNow, onEdit } = p;
  useEffect(() => {
    const el = bodyRef.current;
    if (!el || editingNow) return;
    const onBeforeInput = (e: InputEvent) => {
      if (e.target !== el || !e.data || e.isComposing) return;
      e.preventDefault();
      if (!readOnlyNow) onEdit({ value: e.data, mode: 'enter' });
    };
    el.addEventListener('beforeinput', onBeforeInput);
    return () => el.removeEventListener('beforeinput', onBeforeInput);
  }, [editingNow, readOnlyNow, onEdit]);

  const assist = useFormulaAssist({
    value: p.editing?.value ?? '',
    onChange: (v) => p.editing && p.onEdit({ ...p.editing, value: v }),
    fns: p.fns ?? [],
    names: p.names,
    lang: p.lang ?? 'es',
    field: editorRef,
    listId: `rc-fx-cell-${sheet.id}`,
    label: p.labels.suggestions,
  });

  const onEditorKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    const ed = p.editing;
    if (!ed) return;
    if (assist.onKeyDown(e)) return; // sugerencias de funciones y F4
    if (e.key === 'Escape') {
      e.preventDefault();
      p.onEdit(null);
      bodyRef.current?.focus({ preventScroll: true });
    } else if (e.key === 'Enter' && !e.altKey && (e.ctrlKey || e.metaKey) && p.onCommitAll) {
      e.preventDefault();
      p.onCommitAll();
    } else if (e.key === 'Enter' && !e.altKey) {
      e.preventDefault();
      p.onCommit(e.shiftKey ? 'up' : 'down');
    } else if (e.key === 'Tab') {
      e.preventDefault();
      p.onCommit(e.shiftKey ? 'left' : 'right');
    } else if (ed.mode === 'enter' && ['ArrowDown', 'ArrowUp', 'ArrowLeft', 'ArrowRight'].includes(e.key)) {
      e.preventDefault();
      p.onCommit(({ ArrowDown: 'down', ArrowUp: 'up', ArrowLeft: 'left', ArrowRight: 'right' } as const)[e.key as 'ArrowDown']);
    } else if (e.key === 'Enter' && e.altKey) {
      e.preventDefault();
      const el = e.currentTarget;
      const pos = el.selectionStart;
      p.onEdit({ ...ed, value: `${ed.value.slice(0, pos)}\n${ed.value.slice(el.selectionEnd)}` });
      requestAnimationFrame(() => el.setSelectionRange(pos + 1, pos + 1));
    }
  };

  // ---- dibujo

  const activeCell = p.getCell(active.r, active.c);
  const activeNf = p.getMark?.(active.r, active.c)?.s?.nf ?? activeCell?.s?.nf;
  const activeText = activeCell?.v ? formatValue(activeCell.v, activeNf, settings) : activeCell?.i ?? '';
  const editorBox = (() => {
    const m = mergeAt(active) ?? { r0: active.r, c0: active.c, r1: active.r, c1: active.c };
    const left = hw + cols.start(m.c0) - (m.c0 >= fc ? scroll.x : 0);
    const top = hh + rows.start(m.r0) - (m.r0 >= fr ? scroll.y : 0);
    return { left, top, minWidth: cols.start(m.c1 + 1) - cols.start(m.c0), minHeight: rows.start(m.r1 + 1) - rows.start(m.r0) };
  })();

  const assistW = Math.max(200, Math.min(400, hw + view.w - 8));

  const colHeaders = (from: number, to: number, ox: number) => {
    const out: ReactNode[] = [];
    for (let c = from; c <= to; c++) {
      const w = cols.size(c);
      if (!w) continue;
      const on = many ? areas.some((x) => c >= x.c0 && c <= x.c1) : c >= sel.c0 && c <= sel.c1;
      out.push(
        <div key={c} className={`rc-head rc-head--col${on ? ' is-on' : ''}`} style={{ left: cols.start(c) - ox, width: w, height: hh }}>
          {colLetters(c)}
          <span className="rc-head__resize rc-head__resize--col" data-resize={c} aria-hidden="true" />
        </div>,
      );
    }
    return out;
  };
  // Mientras un filtro oculta filas, los números de las que se ven en su rango van en color (como en Excel).
  const filtering = (p.filters ?? []).filter((f) => f.filtering).map((f) => f.rect);
  const rowHeaders = (from: number, to: number, oy: number) => {
    const out: ReactNode[] = [];
    for (let r = from; r <= to; r++) {
      const h = rows.size(r);
      if (!h) continue;
      const on = many ? areas.some((x) => r >= x.r0 && r <= x.r1) : r >= sel.r0 && r <= sel.r1;
      const shown = filtering.some((f) => r > f.r0 && r <= f.r1);
      out.push(
        <div key={r} className={`rc-head rc-head--row${on ? ' is-on' : ''}${shown ? ' is-filtered' : ''}`} style={{ top: rows.start(r) - oy, height: h, width: hw }}>
          {r + 1}
          <span className="rc-head__resize rc-head__resize--row" data-resize={r} aria-hidden="true" />
        </div>,
      );
    }
    return out;
  };

  const wrapClass = `rc-grid-wrap${p.gridlines ? '' : ' no-gridlines'}${drag ? ' is-dragging' : ''}`;
  const announce = p.drawings?.announce || p.labels.cell(a1(active.r, active.c), activeText);
  const dw = p.drawings ?? null;
  const layer = (part: (o: Drawing) => boolean, ox: number, oy: number) => dw && <DrawingLayer ctl={dw} rows={rows} cols={cols} ox={ox} oy={oy} part={part} />;
  const toSheet = (clientX: number, clientY: number) => {
    const rect = bodyRef.current!.getBoundingClientRect();
    const x = clientX - rect.left;
    const y = clientY - rect.top;
    return { x: x < frozenW ? x : x + scroll.x, y: y < frozenH ? y : y + scroll.y };
  };
  // El cuadro para escribir el texto de una forma: en la pantalla, donde se ve la forma.
  const editedObj = dw?.editing ? dw.objects.find((o) => o.id === dw.editing!.id) : undefined;
  const editedBox = editedObj && (() => {
    const b = boxOf(dw!.preview?.[editedObj.id] ?? editedObj, rows, cols);
    return { ...b, left: hw + b.left - (editedObj.c >= fc ? scroll.x : 0), top: hh + b.top - (editedObj.r >= fr ? scroll.y : 0) };
  })();
  const am = mergeAt(active);
  const ac = am ? { r: am.r0, c: am.c0 } : active;
  // aria-activedescendant solo apunta a una celda que está dibujada.
  const activeShown = rows.size(ac.r) > 0 && cols.size(ac.c) > 0 && (ac.r < fr || (ac.r >= r0 && ac.r <= r1)) && (ac.c < fc || (ac.c >= c0 && ac.c <= c1));
  // Lo que acompaña a la celda activa va fuera de la cuadrícula (nada lo tapa), solo si la celda se ve: no bajo los
  // títulos ni bajo las filas o columnas inmovilizadas (más allá del borde, el contenedor lo recorta).
  const boxSeen = main && activeShown && editorBox.left >= hw + (ac.c >= fc ? frozenW : 0) && editorBox.top >= hh + (ac.r >= fr ? frozenH : 0);
  const listLabel = !p.editing && boxSeen ? p.validation?.list ?? null : null;
  const link = boxSeen && !p.editing ? p.link ?? null : null;
  // La tarjeta del vínculo ocupa el lugar del mensaje de entrada de la validación (los dos van bajo la celda).
  const tip = boxSeen && !link && !(p.editing && assist.panel) ? p.validation?.tip ?? null : null;
  const tipId = `rc-input-tip-${sheet.id}`;
  const dropH = Math.min(editorBox.minHeight, Math.round(22 * zoom));

  const ol = p.outline;
  return (
    <div className="rc-grid-outer" style={{ ['--rc-zoom' as string]: String(zoom) }}>
      {ol && rowLv > 0 && (
        <>
          <OutlineLevels axis="row" levels={rowLv} slot={slot} at={{ left: 0, top: oh + (bandH - slot) / 2, width: ow, height: slot }} readOnly={ol.readOnly}
            labels={ol.labels} onLevel={ol.onLevel} />
          <OutlineLane axis="row" groups={rowGroups} sizes={rows} frozen={fr} scroll={scroll.y} first={r0} last={r1} slot={slot} offset={oh + bandH}
            thickness={ow} readOnly={ol.readOnly} name={(i) => String(i + 1)} labels={ol.labels} onToggle={ol.onToggle} />
        </>
      )}
      {ol && colLv > 0 && (
        <>
          <OutlineLevels axis="col" levels={colLv} slot={slot} at={{ top: 0, left: ow + (bandW - slot) / 2, width: slot, height: oh }} readOnly={ol.readOnly}
            labels={ol.labels} onLevel={ol.onLevel} />
          <OutlineLane axis="col" groups={colGroups} sizes={cols} frozen={fc} scroll={scroll.x} first={c0} last={c1} slot={slot} offset={ow + bandW}
            thickness={oh} readOnly={ol.readOnly} name={colLetters} labels={ol.labels} onToggle={ol.onToggle} />
        </>
      )}
      <div ref={wrapRef} className={wrapClass} style={{
        ['--rc-zoom' as string]: String(zoom), ['--hw' as string]: `${hw}px`, ['--hh' as string]: `${hh}px`,
        ...(ow || oh ? { left: ow + bandW - hw, top: oh + bandH - hh } : {}),
      }}
        onContextMenu={(e) => {
          e.preventDefault();
          const el = e.target as HTMLElement;
          p.onContextMenu(e.clientX, e.clientY, el.closest('.rc-head--col') ? 'col' : el.closest('.rc-head--row') ? 'row' : 'cell');
        }}>
        {colHeads && rowHeads && <div className="rc-grid-corner" aria-hidden="true" onPointerDown={() => p.onSelect({ active: { r: 0, c: 0 }, anchor: { r: 0, c: 0 }, focus: { r: sheet.row_count - 1, c: sheet.col_count - 1 } })} />}
        {colHeads && (
          <div className="rc-grid-colheads" aria-hidden="true" style={{ width: view.w }} onPointerDown={(e) => onHeaderPointerDown('col', e)} onPointerMove={(e) => onHeaderPointerMove('col', e)}
            onPointerUp={onHeaderPointerUp} onDoubleClick={(e) => onHeaderDoubleClick('col', e)}>
            {colHeaders(c0, c1, scroll.x)}
            {fc > 0 && <div className="rc-grid-frozenhead" style={{ width: frozenW }}>{colHeaders(0, fc - 1, 0)}</div>}
          </div>
        )}
        {rowHeads && (
          <div className="rc-grid-rowheads" aria-hidden="true" style={{ height: view.h }} onPointerDown={(e) => onHeaderPointerDown('row', e)} onPointerMove={(e) => onHeaderPointerMove('row', e)}
            onPointerUp={onHeaderPointerUp} onDoubleClick={(e) => onHeaderDoubleClick('row', e)}>
            {rowHeaders(r0, r1, scroll.y)}
            {fr > 0 && <div className="rc-grid-frozenhead rc-grid-frozenhead--row" style={{ height: frozenH }}>{rowHeaders(0, fr - 1, 0)}</div>}
          </div>
        )}
        <div ref={bodyRef} className="rc-grid-body" role="grid" tabIndex={0} aria-label={p.labels.grid} aria-rowcount={sheet.row_count} aria-colcount={sheet.col_count}
          aria-multiselectable="true" aria-readonly={p.readOnly} aria-activedescendant={activeShown ? cellId(key(ac.r, ac.c)) : undefined}
          aria-describedby={tip ? tipId : undefined}
          onKeyDown={onKeyDown} onScroll={(e) => {
            const { scrollLeft: x, scrollTop: y } = e.currentTarget;
            setScroll({ x, y });
            pane?.onScrollPos(x, y);
          }}
          onPointerDown={onBodyPointerDown} onPointerMove={onBodyPointerMove} onPointerUp={onBodyPointerUp} onDoubleClick={onDoubleClick}>
          <div className="rc-grid-canvas" style={{ width: cols.total, height: rows.total }}>
            {/* Las celdas van en su posición real: el desplazamiento nativo las mueve sin retraso. */}
            {renderBlock(r0, r1, c0, c1, 0, 0)}
            {circleMarks(r0, r1, c0, c1, 0, 0)}
            {pivotBoxes(r0, r1, c0, c1, 0, 0)}
            {selectionBox(0, 0, { r0, c0, r1, c1 })}
            {layer((o) => o.r >= fr && o.c >= fc, 0, 0)}
            {p.pageLines && (() => {
              const { area, rows: pr, cols: pc, manualRows, manualCols } = p.pageLines;
              const left = cols.start(area.c0);
              const top = rows.start(area.r0);
              const w = cols.start(area.c1 + 1) - left;
              const h = rows.start(area.r1 + 1) - top;
              return (
                <div className="rc-grid-pages" aria-hidden="true">
                  <div className="rc-grid-pages__area" style={{ left, top, width: w, height: h }} />
                  {pr.map((r) => (
                    <div key={`r${r}`} className={`rc-grid-pages__line rc-grid-pages__line--row${manualRows.includes(r) ? ' is-manual' : ''}`}
                      style={{ left, top: rows.start(r), width: w }} />
                  ))}
                  {pc.map((c) => (
                    <div key={`c${c}`} className={`rc-grid-pages__line rc-grid-pages__line--col${manualCols.includes(c) ? ' is-manual' : ''}`}
                      style={{ left: cols.start(c), top, height: h }} />
                  ))}
                </div>
              );
            })()}
            {(fr > 0 || fc > 0) && (
              // Filas y columnas inmovilizadas: quedan fijas en la esquina con «sticky», dentro de la cuadrícula.
              <div className="rc-grid-sticky">
                {fr > 0 && (
                  <div className="rc-grid-frozen rc-grid-frozen--top" style={{ height: frozenH, width: view.w }}>
                    {renderBlock(0, fr - 1, c0, c1, scroll.x, 0)}
                    {circleMarks(0, fr - 1, c0, c1, scroll.x, 0)}
                    {pivotBoxes(0, fr - 1, c0, c1, scroll.x, 0)}
                    {selectionBox(scroll.x, 0, { r0: 0, c0, r1: fr - 1, c1 })}
                    {layer((o) => o.r < fr && o.c >= fc, scroll.x, 0)}
                  </div>
                )}
                {fc > 0 && (
                  <div className="rc-grid-frozen rc-grid-frozen--left" style={{ width: frozenW, height: view.h }}>
                    {renderBlock(r0, r1, 0, fc - 1, 0, scroll.y)}
                    {circleMarks(r0, r1, 0, fc - 1, 0, scroll.y)}
                    {pivotBoxes(r0, r1, 0, fc - 1, 0, scroll.y)}
                    {selectionBox(0, scroll.y, { r0, c0: 0, r1, c1: fc - 1 })}
                    {layer((o) => o.r >= fr && o.c < fc, 0, scroll.y)}
                  </div>
                )}
                {fr > 0 && fc > 0 && (
                  <div className="rc-grid-frozen rc-grid-frozen--corner" style={{ width: frozenW, height: frozenH }}>
                    {renderBlock(0, fr - 1, 0, fc - 1, 0, 0)}
                    {circleMarks(0, fr - 1, 0, fc - 1, 0, 0)}
                    {pivotBoxes(0, fr - 1, 0, fc - 1, 0, 0)}
                    {selectionBox(0, 0, { r0: 0, c0: 0, r1: fr - 1, c1: fc - 1 })}
                    {layer((o) => o.r < fr && o.c < fc, 0, 0)}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
        {main && <span className="sr-only" aria-live="polite">{announce}</span>}
        {dw?.mode && <DrawingZone ctl={dw} toSheet={toSheet} zoom={zoom} onWheel={(dx, dy) => bodyRef.current?.scrollBy(dx, dy)} />}
        {dw && editedBox && main && <DrawingEditor ctl={dw} box={editedBox} zoom={zoom} onDone={() => bodyRef.current?.focus({ preventScroll: true })} />}
        {resizing && (
          <div className={`rc-grid-guide rc-grid-guide--${resizing.axis}`} aria-hidden="true"
            style={resizing.axis === 'col'
              ? { left: hw + cols.start(resizing.index + 1) - (resizing.index >= fc ? scroll.x : 0) + resizing.delta }
              : { top: hh + rows.start(resizing.index + 1) - (resizing.index >= fr ? scroll.y : 0) + resizing.delta }} />
        )}
        {p.editing && (
          <textarea ref={editorRef} className="rc-grid-editor" aria-label={a1(active.r, active.c)} value={p.editing.value} spellCheck={false} maxLength={32767}
            onChange={(e) => p.onEdit({ ...p.editing!, value: e.target.value })} onKeyDown={onEditorKey} onSelect={assist.sync} onClick={assist.sync}
            onFocus={assist.onFocus} onBlur={assist.onBlur} {...(fromBar ? {} : assist.a11y)}
            style={{ left: editorBox.left, top: editorBox.top, minWidth: editorBox.minWidth, minHeight: editorBox.minHeight, ...cellCss(ownStyle(active.r, active.c, activeCell?.s ?? null), false, false, false, paint) }} />
        )}
        {listLabel && (
          <button type="button" className="rc-grid-dropdown" tabIndex={-1} aria-haspopup="listbox" aria-label={listLabel} title={listLabel}
            style={{ left: editorBox.left + editorBox.minWidth + 1, top: editorBox.top + editorBox.minHeight - dropH, width: Math.round(18 * Math.max(1, zoom)), height: dropH }}
            onPointerDown={(e) => e.stopPropagation()} onClick={() => p.onValidationList?.()}>
            <ChevronDown size={12} aria-hidden="true" />
          </button>
        )}
        {tip && (
          <div id={tipId} className="rc-grid-tip" role="tooltip" style={{
            left: Math.max(4, Math.min(editorBox.left + 6, hw + view.w - 270)),
            ...(editorBox.top + editorBox.minHeight + 96 > view.h + hh
              ? { bottom: `calc(100% - ${editorBox.top}px + 4px)` }
              : { top: editorBox.top + editorBox.minHeight + 4 }),
          }}>
            {tip.title && <b>{tip.title}</b>}
            {tip.text && <span>{tip.text}</span>}
          </div>
        )}
        {link && (
          <div className="rc-grid-link" role="group" aria-label={link.labels.card} style={{
            left: Math.max(4, Math.min(editorBox.left + 6, hw + view.w - 320)),
            ...(editorBox.top + editorBox.minHeight + 72 > view.h + hh
              ? { bottom: `calc(100% - ${editorBox.top}px + 4px)` }
              : { top: editorBox.top + editorBox.minHeight + 4 }),
          }} onPointerDown={(e) => e.stopPropagation()}>
            {link.href ? (
              <a className="rc-grid-link__go" href={link.href} rel="noopener noreferrer"
                {...(/^(https?|ftp):/i.test(link.href) ? { target: '_blank', title: link.labels.opens } : {})}>
                <ExternalLink size={13} aria-hidden="true" />
                <span>{link.label}</span>
              </a>
            ) : (
              <button type="button" className="rc-grid-link__go" onClick={() => p.onLink?.('follow')}>
                <span>{link.label}</span>
              </button>
            )}
            {link.labels.edit && (
              <button type="button" className="rc-grid-link__btn" aria-label={link.labels.edit} title={link.labels.edit} onClick={() => p.onLink?.('edit')}>
                <Pencil size={13} aria-hidden="true" />
              </button>
            )}
            {link.labels.remove && (
              <button type="button" className="rc-grid-link__btn" aria-label={link.labels.remove} title={link.labels.remove} onClick={() => p.onLink?.('remove')}>
                <Link2Off size={13} aria-hidden="true" />
              </button>
            )}
            {link.tip && <span className="rc-grid-link__tip">{link.tip}</span>}
          </div>
        )}
        {p.editing && !fromBar && assist.panel && (
          <div className="rc-grid-assist" style={{
            // Dentro de la hoja: debajo de la celda (o arriba si no cabe) y recorrida a la izquierda si llega al borde.
            width: assistW, left: Math.max(4, Math.min(editorBox.left, hw + view.w - assistW - 4)),
            ...(editorBox.top + editorBox.minHeight + 250 > view.h + hh
              ? { bottom: `calc(100% - ${editorBox.top}px + 2px)` }
              : { top: editorBox.top + editorBox.minHeight + 2 }),
          }}>
            {assist.panel}
          </div>
        )}
      </div>
    </div>
  );
}
