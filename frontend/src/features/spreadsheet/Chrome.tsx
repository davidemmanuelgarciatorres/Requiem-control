import { useCallback, useEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type ReactNode, type RefObject } from 'react';
import {
  AlignCenter, AlignLeft, AlignRight, ArrowDownToLine, ArrowUpToLine, Baseline, Bold, Check, ChevronDown, DecimalsArrowLeft, DecimalsArrowRight, DollarSign, Eye, FoldVertical, Grid3x3, Italic,
  PaintBucket, Paintbrush, Percent, Plus, Redo2, Strikethrough, TableCellsMerge, Underline, Undo2, WrapText, X,
} from 'lucide-react';
import { usePreferences } from '../../app/preferences';
import { interpolate } from '../../lib/format';
import { useFormulaAssist } from './FormulaAssist';
import { isAvailable, MENU_IDS, MENUS, type ContextMenuId, type MenuId } from './menus';
import type { FunctionInfo } from './model/formula';
import { NUMBER_FORMATS } from './model/numfmt';
import type { CellStyle, DefinedName, SheetMeta, StylePatch } from './model/types';

/** Comandos que no cambian el libro (los puede usar quien solo tiene permiso de lectura). */
export const READ_ONLY_OK = new Set(['open', 'recent', 'export', 'download', 'info', 'history', 'settings', 'account', 'helpLink', 'reportProblem', 'exit', 'copy', 'goTo', 'find',
  'gridlines', 'headings', 'outlineSymbols', 'formulaBar', 'zoomIn', 'zoomOut', 'zoom100', 'zoomSelection', 'fullscreen', 'newWindow', 'shortcuts', 'save',
  'showFormulas', 'errorCheck', 'tracePrecedents', 'traceDependents', 'evaluate', 'watchWindow', 'functionList', 'nameManager', 'xmlExport',
  'print', 'printPreview', 'printView', 'normalView', 'pageBreakPreview', 'selectObjects', 'selectionPane', 'objectFormat', 'saveChartImage',
  'pivotFieldList', 'goToSpecial', 'selectFormulas', 'selectConstants', 'selectCondFormats', 'selectValidation', 'split', 'accessibility', 'columnStats',
  'aiAssistant', 'aiFormula', 'aiAnalyze', 'aiClean', 'aiReport', 'aiExplain', 'aiHistory']);

export const PALETTE = ['#F4F7FB', '#B3BCCB', '#8590A3', '#4A5568', '#1F2633', '#030407', '#B8F0CC', '#7DD3FC', '#C4B5FD', '#F9A8D4', '#FCA5A5', '#FCD34D',
  '#22C55E', '#0EA5E9', '#8B5CF6', '#EC4899', '#EF4444', '#F59E0B', '#166534', '#075985', '#5B21B6', '#9D174D', '#991B1B', '#92400E'];

type Handlers = Record<string, () => void>;

/**
 * Posición fija junto al botón, calculada al abrir: las barras se desplazan en horizontal (en el teléfono) y
 * recortarían un panel con posición absoluta. En la mitad derecha de la pantalla el panel se alinea a la derecha.
 */
function anchoredStyle(anchor: HTMLElement | null, up = false): CSSProperties {
  const a = anchor?.getBoundingClientRect();
  if (!a) return { position: 'fixed', visibility: 'hidden' };
  const side: CSSProperties = a.left > window.innerWidth / 2 ? { right: Math.max(8, window.innerWidth - a.right) } : { left: Math.max(8, a.left) };
  return up
    ? { position: 'fixed', ...side, bottom: window.innerHeight - a.top + 4, maxHeight: Math.max(160, a.top - 12) }
    : { position: 'fixed', ...side, top: a.bottom + 4, maxHeight: Math.max(160, window.innerHeight - a.bottom - 12) };
}

/** Cierra el panel al tocar fuera, al desplazar la página o al cambiar el tamaño de la ventana. */
function useDismiss(open: boolean, onClose: () => void, anchor: RefObject<HTMLElement | null>, panel: RefObject<HTMLElement | null>) {
  useEffect(() => {
    if (!open) return;
    const inside = (n: EventTarget | null) => !!n && (panel.current?.contains(n as Node) || anchor.current?.contains(n as Node));
    const down = (e: PointerEvent) => {
      if (!inside(e.target)) onClose();
    };
    const scroll = (e: Event) => {
      if (!panel.current?.contains(e.target as Node)) onClose();
    };
    document.addEventListener('pointerdown', down);
    window.addEventListener('scroll', scroll, true);
    window.addEventListener('resize', onClose);
    return () => {
      document.removeEventListener('pointerdown', down);
      window.removeEventListener('scroll', scroll, true);
      window.removeEventListener('resize', onClose);
    };
  }, [open, onClose, anchor, panel]);
}

/** Estado de un panel desplegable: abierto/cerrado, su posición y sus referencias. */
function usePopup(up = false) {
  const [state, setState] = useState<{ open: boolean; style: CSSProperties }>({ open: false, style: {} });
  const anchor = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const close = useCallback(() => setState((x) => (x.open ? { ...x, open: false } : x)), []);
  const show = useCallback(() => setState({ open: true, style: anchoredStyle(anchor.current, up) }), [up]);
  useDismiss(state.open, close, anchor, panel);
  useEffect(() => {
    if (state.open) focusFirst(panel);
  }, [state.open]);
  return { open: state.open, style: state.style, anchor, panel, close, show, toggle: () => (state.open ? close() : show()) };
}

function focusFirst(panel: RefObject<HTMLElement | null>) {
  requestAnimationFrame(() => panel.current?.querySelector<HTMLElement>('[role^=menuitem]:not([disabled]), button:not([disabled])')?.focus());
}

/** Flechas arriba/abajo recorren las opciones; Escape cierra y devuelve el foco al botón. */
function listKeys(e: KeyboardEvent<HTMLDivElement>, close: () => void, anchor: RefObject<HTMLElement | null>) {
  const items = [...e.currentTarget.querySelectorAll<HTMLButtonElement>('[role^=menuitem]:not([disabled])')];
  const i = items.indexOf(document.activeElement as HTMLButtonElement);
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault();
    items[(i + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length]?.focus();
  } else if (e.key === 'Escape') {
    e.preventDefault();
    e.stopPropagation();
    close();
    anchor.current?.focus();
  }
}

function MenuButton({ id, open, style, onOpen, onClose, handlers, readOnly, onSwitch, buttonRef, contextual, checked }: {
  id: MenuId; open: boolean; style: CSSProperties; onOpen: () => void; onClose: () => void; handlers: Handlers; readOnly: boolean;
  onSwitch: (dir: 1 | -1) => void; buttonRef: (el: HTMLButtonElement | null) => void; contextual: boolean; checked: Record<string, boolean>;
}) {
  const { t } = usePreferences();
  const s = t.sheets;
  const cmd = s.cmd as Record<string, string>;
  const anchor = useRef<HTMLButtonElement | null>(null);
  const panel = useRef<HTMLDivElement>(null);
  useDismiss(open, onClose, anchor, panel);
  useEffect(() => {
    if (open) focusFirst(panel);
  }, [open]);
  return (
    <div className="rc-sheet-menu">
      <button ref={(el) => {
        anchor.current = el;
        buttonRef(el);
      }} type="button" data-menu={id} className={contextual ? 'is-contextual' : undefined} aria-haspopup="menu" aria-expanded={open}
        onClick={() => (open ? onClose() : onOpen())}>
        {s.menu[id]}
      </button>
      {open && (
        <div ref={panel} role="menu" aria-label={s.menu[id]} className="rc-sheet-menu__list" style={style}
          onKeyDown={(e) => {
            if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
              e.preventDefault();
              onSwitch(e.key === 'ArrowRight' ? 1 : -1);
            } else listKeys(e, onClose, anchor);
          }}>
          {MENUS[id].map((item, i) => {
            if ('sep' in item) return <div key={`sep-${i}`} role="separator" className="rc-sheet-menu__sep" />;
            const pending = !isAvailable(item);
            const blocked = pending || (readOnly && !READ_ONLY_OK.has(item.id));
            // Una casilla (p. ej. «Fila de totales»): se marca o desmarca, como en las opciones de estilo de Excel.
            const box = !pending && item.id in checked;
            return (
              <button key={item.id} type="button" role={box ? 'menuitemcheckbox' : 'menuitem'} aria-checked={box ? checked[item.id] : undefined}
                disabled={blocked} title={pending ? interpolate(s.pendingHint, { n: item.phase }) : undefined}
                onClick={() => {
                  onClose();
                  handlers[item.id]?.();
                }}>
                <span className={box ? 'rc-sheet-menu__box' : undefined}>
                  {box && <Check size={14} aria-hidden="true" className={checked[item.id] ? undefined : 'is-off'} />}
                  {cmd[item.id] ?? item.id}
                </span>{' '}
                {pending ? <span className="rc-sheet-phase">{interpolate(s.phase, { n: item.phase })}</span> : item.shortcut && <kbd>{item.shortcut}</kbd>}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

/**
 * La barra de menús. `contextual`: los menús que aparecen solo en contexto (al final, resaltados, como las pestañas
 * contextuales de Excel); `checked`: el estado de las opciones que son casillas.
 */
export function MenuBar({ handlers, readOnly, contextual = [], checked = {} }: {
  handlers: Handlers; readOnly: boolean; contextual?: ContextMenuId[]; checked?: Record<string, boolean>;
}) {
  const { t } = usePreferences();
  const [open, setOpen] = useState<{ id: MenuId; style: CSSProperties } | null>(null);
  const buttons = useRef<Partial<Record<MenuId, HTMLButtonElement | null>>>({});
  const close = useCallback(() => setOpen(null), []);
  const show = (id: MenuId) => setOpen({ id, style: anchoredStyle(buttons.current[id] ?? null) });
  const ids: MenuId[] = [...MENU_IDS, ...contextual];
  // Si el menú abierto deja de estar (la celda activa salió de la tabla), queda cerrado.
  const openId = open && ids.includes(open.id) ? open.id : null;
  return (
    <nav className="rc-sheet-menubar" aria-label={t.sheets.menus}>
      {ids.map((id, i) => (
        <MenuButton key={id} id={id} open={openId === id} style={open?.style ?? {}} onOpen={() => show(id)} onClose={close} handlers={handlers}
          readOnly={readOnly} contextual={i >= MENU_IDS.length} checked={checked} buttonRef={(el) => {
            buttons.current[id] = el;
          }}
          onSwitch={(dir) => show(ids[(i + dir + ids.length) % ids.length] ?? id)} />
      ))}
    </nav>
  );
}

function ColorButton({ label, icon, value, onPick, disabled }: { label: string; icon: ReactNode; value?: string; onPick: (c: string | null) => void; disabled: boolean }) {
  const { t } = usePreferences();
  const { open, style, anchor, panel, close, toggle } = usePopup();
  return (
    <>
      <button ref={anchor} type="button" className="rc-sheet-tool" aria-label={label} title={label} aria-haspopup="true"
        aria-expanded={open} disabled={disabled} onClick={toggle}>
        {icon}
        <span className="rc-sheet-swatch" style={{ background: value ?? 'transparent' }} />
      </button>
      {open && (
        <div ref={panel} className="rc-sheet-pop__panel" style={style} role="group" aria-label={label}
          onKeyDown={(e) => e.key === 'Escape' && (e.stopPropagation(), close(), anchor.current?.focus())}>
          <div className="rc-sheet-palette">
            {PALETTE.map((c) => (
              <button key={c} type="button" style={{ background: c }} aria-label={c} title={c} onClick={() => { onPick(c); close(); }} />
            ))}
          </div>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={() => { onPick(null); close(); }}>{t.sheets.noColor}</button>
        </div>
      )}
    </>
  );
}

export type BorderKind = 'all' | 'outer' | 'top' | 'bottom' | 'none';

function BordersButton({ disabled, onBorders }: { disabled: boolean; onBorders: (kind: BorderKind) => void }) {
  const { t } = usePreferences();
  const s = t.sheets;
  const { open, style, anchor, panel, close, toggle } = usePopup();
  const items = [['all', s.bordersAll], ['outer', s.bordersOuter], ['top', s.bordersTop], ['bottom', s.bordersBottom], ['none', s.bordersNone]] as const;
  return (
    <>
      <button ref={anchor} type="button" className="rc-sheet-tool" aria-label={s.borders} title={s.borders} aria-haspopup="menu"
        aria-expanded={open} disabled={disabled} onClick={toggle}>
        <Grid3x3 size={16} />
        <ChevronDown size={12} />
      </button>
      {open && (
        <div ref={panel} className="rc-sheet-pop__panel" style={style} role="menu" aria-label={s.borders} onKeyDown={(e) => listKeys(e, close, anchor)}>
          {items.map(([k, label]) => (
            <button key={k} type="button" role="menuitem" className="rc-sheet-pop__item" onClick={() => { onBorders(k); close(); }}>{label}</button>
          ))}
        </div>
      )}
    </>
  );
}

type ToolbarProps = {
  handlers: Handlers;
  style: CellStyle | null;
  onStyle: (p: StylePatch) => void;
  onBorders: (kind: BorderKind) => void;
  readOnly: boolean;
  canUndo: boolean;
  canRedo: boolean;
  zoom: number;
  onZoom: (z: number) => void;
  painting: boolean;
};

const FONTS = ['Inter', 'Arial', 'Calibri', 'Verdana', 'Georgia', 'Times New Roman', 'Courier New', 'Roboto Mono'];
const SIZES = [6, 8, 9, 10, 11, 12, 14, 16, 18, 20, 24, 28, 36, 48, 72];
export const ZOOMS = [0.5, 0.75, 0.9, 1, 1.25, 1.5, 2];

export function Toolbar(p: ToolbarProps) {
  const { t } = usePreferences();
  const s = t.sheets;
  const cmd = s.cmd;
  const st = p.style;
  const dis = p.readOnly;
  // Función que dibuja (no un componente definido dentro de otro: eso volvería a montar los botones y perdería el foco).
  const tool = (id: keyof typeof cmd, icon: ReactNode, on?: boolean) => (
    <button key={id} type="button" className={`rc-sheet-tool${on ? ' is-on' : ''}`} aria-label={cmd[id]} title={cmd[id]} aria-pressed={on === undefined ? undefined : on}
      disabled={dis} onClick={() => p.handlers[id]?.()}>
      {icon}
    </button>
  );
  const nfKey = (Object.entries(NUMBER_FORMATS).find(([, v]) => v === (st?.nf ?? 'General'))?.[0] ?? '') as keyof typeof s.numberFormats | '';
  const zooms = ZOOMS.includes(p.zoom) ? ZOOMS : [...ZOOMS, p.zoom].sort((a, b) => a - b);
  return (
    <div className="rc-sheet-toolbar" role="toolbar" aria-label={s.toolbar}>
      <button type="button" className="rc-sheet-tool" aria-label={s.undo} title={`${s.undo} (Ctrl+Z)`} disabled={dis || !p.canUndo} onClick={() => p.handlers.undo?.()}><Undo2 size={16} /></button>
      <button type="button" className="rc-sheet-tool" aria-label={s.redo} title={`${s.redo} (Ctrl+Y)`} disabled={dis || !p.canRedo} onClick={() => p.handlers.redo?.()}><Redo2 size={16} /></button>
      {tool('formatPainter', <Paintbrush size={16} />, p.painting)}
      <span className="rc-sheet-toolbar__sep" />
      <label className="sr-only" htmlFor="rc-zoom">{s.zoom}</label>
      <select id="rc-zoom" className="rc-sheet-select" value={String(p.zoom)} onChange={(e) => p.onZoom(Number(e.target.value))}>
        {zooms.map((z) => <option key={z} value={String(z)}>{Math.round(z * 100)} %</option>)}
      </select>
      <span className="rc-sheet-toolbar__sep" />
      <button type="button" className="rc-sheet-tool" aria-label={s.numberFormats.currency} title={s.numberFormats.currency} disabled={dis} onClick={() => p.onStyle({ nf: NUMBER_FORMATS.currency })}><DollarSign size={16} /></button>
      <button type="button" className="rc-sheet-tool" aria-label={s.numberFormats.percent} title={s.numberFormats.percent} disabled={dis} onClick={() => p.onStyle({ nf: NUMBER_FORMATS.percent })}><Percent size={16} /></button>
      {tool('decimalsLess', <DecimalsArrowLeft size={16} />)}
      {tool('decimalsMore', <DecimalsArrowRight size={16} />)}
      <label className="sr-only" htmlFor="rc-nf">{cmd.numberFormat}</label>
      <select id="rc-nf" className="rc-sheet-select" value={nfKey} disabled={dis}
        onChange={(e) => (e.target.value === '__more' ? p.handlers.numberFormat?.() : p.onStyle({ nf: e.target.value === 'general' ? null : NUMBER_FORMATS[e.target.value as keyof typeof NUMBER_FORMATS] }))}>
        {!nfKey && <option value="">{st?.nf}</option>}
        {Object.keys(NUMBER_FORMATS).map((k) => <option key={k} value={k}>{s.numberFormats[k as keyof typeof s.numberFormats]}</option>)}
        <option value="__more">{cmd.numberFormat}…</option>
      </select>
      <span className="rc-sheet-toolbar__sep" />
      <label className="sr-only" htmlFor="rc-font">{s.font}</label>
      <select id="rc-font" className="rc-sheet-select" value={st?.ff ?? 'Inter'} disabled={dis} onChange={(e) => p.onStyle({ ff: e.target.value === 'Inter' ? null : e.target.value })}>
        {FONTS.map((f) => <option key={f} value={f}>{f}</option>)}
      </select>
      <label className="sr-only" htmlFor="rc-size">{s.fontSize}</label>
      <select id="rc-size" className="rc-sheet-select rc-sheet-select--narrow" value={String(st?.fs ?? 10)} disabled={dis}
        onChange={(e) => p.onStyle({ fs: Number(e.target.value) === 10 ? null : Number(e.target.value) })}>
        {SIZES.map((n) => <option key={n} value={String(n)}>{n}</option>)}
      </select>
      <span className="rc-sheet-toolbar__sep" />
      {tool('bold', <Bold size={16} />, !!st?.b)}
      {tool('italic', <Italic size={16} />, !!st?.i)}
      {tool('underline', <Underline size={16} />, st?.u === 'single')}
      {tool('strike', <Strikethrough size={16} />, !!st?.s)}
      <ColorButton label={s.textColor} icon={<Baseline size={16} />} value={st?.fc} disabled={dis} onPick={(c) => p.onStyle({ fc: c })} />
      <ColorButton label={s.fillColor} icon={<PaintBucket size={16} />} value={st?.bg} disabled={dis} onPick={(c) => p.onStyle({ bg: c })} />
      <BordersButton disabled={dis} onBorders={p.onBorders} />
      {tool('merge', <TableCellsMerge size={16} />)}
      <span className="rc-sheet-toolbar__sep" />
      {tool('alignLeft', <AlignLeft size={16} />, st?.ha === 'left')}
      {tool('alignCenter', <AlignCenter size={16} />, st?.ha === 'center')}
      {tool('alignRight', <AlignRight size={16} />, st?.ha === 'right')}
      {tool('alignTop', <ArrowUpToLine size={16} />, st?.va === 'top')}
      {tool('alignMiddle', <FoldVertical size={16} />, st?.va === 'middle')}
      {tool('alignBottom', <ArrowDownToLine size={16} />, !st?.va || st.va === 'bottom')}
      {tool('wrap', <WrapText size={16} />, !!st?.wr)}
    </div>
  );
}

export function FormulaBar({ address, value, editing, readOnly, onAddress, onFocusEdit, onChange, onCommit, onCancel, fns, names = [] }: {
  address: string; value: string; editing: boolean; readOnly: boolean; onAddress: (text: string) => boolean;
  onFocusEdit: () => void; onChange: (v: string) => void; onCommit: (all: boolean) => void; onCancel: () => void; fns: FunctionInfo[];
  /** Nombres definidos de la hoja: se sugieren al escribir y se pueden elegir en el cuadro de nombres. */
  names?: DefinedName[];
}) {
  const { t, lang } = usePreferences();
  const s = t.sheets;
  const formulaRef = useRef<HTMLInputElement>(null);
  const assist = useFormulaAssist({ value, onChange, fns, names, lang: lang === 'en' ? 'en' : 'es', field: formulaRef, listId: 'rc-fx-bar', label: s.suggestedFunctions });
  const [addr, setAddr] = useState(address);
  const [bad, setBad] = useState(false);
  const [shown, setShown] = useState(address);
  if (shown !== address) {
    // La selección cambió: el cuadro de nombre muestra la nueva dirección.
    setShown(address);
    setAddr(address);
    setBad(false);
  }
  return (
    <div className="rc-sheet-formulabar" role="group" aria-label={s.formulaBar}>
      {names.length > 0 && (
        <datalist id="rc-sheet-namebox-list" aria-label={s.nameBoxList}>
          {names.map((n) => <option key={`${n.scope ?? ''}|${n.name}`} value={n.name} />)}
        </datalist>
      )}
      <input className="rc-sheet-namebox" aria-label={s.nameBox} value={addr} aria-invalid={bad || undefined} spellCheck={false}
        list={names.length > 0 ? 'rc-sheet-namebox-list' : undefined}
        onChange={(e) => { setAddr(e.target.value); setBad(false); }}
        onFocus={(e) => e.currentTarget.select()}
        onKeyDown={(e) => {
          if (e.key === 'Enter') {
            e.preventDefault();
            setBad(!onAddress(addr));
          } else if (e.key === 'Escape') {
            setAddr(address);
            setBad(false);
          }
        }} />
      <span className="rc-sheet-fx" aria-hidden="true">fx</span>
      <input ref={formulaRef} className="rc-sheet-formula" aria-label={s.formulaBar} value={value} readOnly={readOnly} spellCheck={false} maxLength={32767}
        onFocus={() => {
          assist.onFocus();
          if (!editing && !readOnly) onFocusEdit();
        }}
        onBlur={assist.onBlur} onChange={(e) => onChange(e.target.value)} onSelect={assist.sync} onClick={assist.sync}
        {...(editing ? assist.a11y : {})}
        onKeyDown={(e) => {
          if (editing && assist.onKeyDown(e)) return;
          if (e.key === 'Enter') {
            e.preventDefault();
            onCommit(e.ctrlKey || e.metaKey); // Ctrl+Enter: en todas las celdas elegidas
          } else if (e.key === 'Escape') {
            e.preventDefault();
            onCancel();
          }
        }} />
      {editing && assist.panel && <div className="rc-sheet-formulabar__assist">{assist.panel}</div>}
    </div>
  );
}

type TabAction = 'rename' | 'duplicate' | 'delete' | 'hide' | 'left' | 'right' | 'show' | 'color';

function SheetTab({ sheet, active, readOnly, onSelect, onAction }: {
  sheet: SheetMeta; active: boolean; readOnly: boolean; onSelect: () => void; onAction: (a: TabAction, color?: string | null) => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets;
  const { open, style, anchor, panel, close, show, toggle } = usePopup(true);
  const act = (a: TabAction, color?: string | null) => {
    close();
    onAction(a, color);
  };
  return (
    <>
      <button ref={anchor} type="button" role="tab" aria-selected={active} aria-haspopup={active && !readOnly ? 'menu' : undefined}
        className={`rc-sheet-tab${active ? ' is-active' : ''}`} style={sheet.color ? { boxShadow: `inset 0 -3px 0 ${sheet.color}` } : undefined}
        onClick={() => (active && !readOnly ? toggle() : onSelect())}
        onContextMenu={(e) => {
          e.preventDefault();
          if (readOnly) return;
          if (!active) onSelect();
          show();
        }}>
        {sheet.name}
        {active && !readOnly && <ChevronDown size={12} aria-hidden="true" />}
      </button>
      {open && (
        <div ref={panel} className="rc-sheet-pop__panel" style={style} role="menu" aria-label={sheet.name} onKeyDown={(e) => listKeys(e, close, anchor)}>
          <button type="button" role="menuitem" className="rc-sheet-pop__item" onClick={() => act('rename')}>{s.sheetRename}</button>
          <button type="button" role="menuitem" className="rc-sheet-pop__item" onClick={() => act('duplicate')}>{s.sheetDuplicate}</button>
          <button type="button" role="menuitem" className="rc-sheet-pop__item" onClick={() => act('hide')}>{s.sheetHide}</button>
          <button type="button" role="menuitem" className="rc-sheet-pop__item" onClick={() => act('left')}>{s.sheetMoveLeft}</button>
          <button type="button" role="menuitem" className="rc-sheet-pop__item" onClick={() => act('right')}>{s.sheetMoveRight}</button>
          <div className="rc-sheet-palette rc-sheet-palette--small" role="group" aria-label={s.sheetColor}>
            {PALETTE.slice(6, 18).map((c) => <button key={c} type="button" style={{ background: c }} aria-label={c} title={c} onClick={() => act('color', c)} />)}
            <button type="button" aria-label={s.noColor} title={s.noColor} onClick={() => act('color', null)}><X size={12} /></button>
          </div>
          <button type="button" role="menuitem" className="rc-sheet-pop__item rc-sheet-pop__item--danger" onClick={() => act('delete')}>{s.sheetDelete}</button>
        </div>
      )}
    </>
  );
}

function HiddenSheets({ hidden, readOnly, onShow }: { hidden: SheetMeta[]; readOnly: boolean; onShow: (s: SheetMeta) => void }) {
  const { t } = usePreferences();
  const s = t.sheets;
  const { open, style, anchor, panel, close, toggle } = usePopup(true);
  return (
    <>
      <button ref={anchor} type="button" className="rc-sheet-tool" aria-label={s.sheetHidden} title={s.sheetHidden}
        aria-haspopup="menu" aria-expanded={open} onClick={toggle}>
        <Eye size={16} />
      </button>
      {open && (
        <div ref={panel} className="rc-sheet-pop__panel" style={style} role="menu" aria-label={s.sheetHidden} onKeyDown={(e) => listKeys(e, close, anchor)}>
          {hidden.map((h) => (
            <button key={h.id} type="button" role="menuitem" className="rc-sheet-pop__item" disabled={readOnly} onClick={() => { close(); onShow(h); }}>
              {interpolate(s.sheetShow, { name: h.name })}
            </button>
          ))}
        </div>
      )}
    </>
  );
}

export function SheetTabs({ sheets, activeId, readOnly, onSelect, onAdd, onAction }: {
  sheets: SheetMeta[]; activeId: string; readOnly: boolean; onSelect: (id: string) => void; onAdd: () => void;
  onAction: (action: TabAction, sheet: SheetMeta, color?: string | null) => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets;
  const visible = sheets.filter((x) => !x.hidden);
  const hidden = sheets.filter((x) => x.hidden);
  return (
    <div className="rc-sheet-tabs">
      {!readOnly && <button type="button" className="rc-sheet-tool" aria-label={s.addSheet} title={s.addSheet} onClick={onAdd}><Plus size={16} /></button>}
      {hidden.length > 0 && <HiddenSheets hidden={hidden} readOnly={readOnly} onShow={(h) => onAction('show', h)} />}
      <div className="rc-sheet-tabs__list" role="tablist" aria-label={s.sheetTabs}>
        {visible.map((sh) => (
          <SheetTab key={sh.id} sheet={sh} active={sh.id === activeId} readOnly={readOnly} onSelect={() => onSelect(sh.id)} onAction={(a, c) => onAction(a, sh, c)} />
        ))}
      </div>
    </div>
  );
}

export type Stats = { count: number; nums: number; sum: number; avg: number; min: number; max: number };

export function StatusBar({ stats, save, zoom, mode, filter }: {
  stats: Stats | null; save: ReactNode; zoom: number; mode?: string | null;
  /** Mientras el filtro oculta filas: «X de Y registros». */
  filter?: string | null;
}) {
  const { t, lang } = usePreferences();
  const s = t.sheets;
  const fmt = (n: number) => new Intl.NumberFormat(lang === 'en' ? 'en-US' : 'es-MX', { maximumFractionDigits: 6 }).format(n);
  return (
    <div className="rc-sheet-status" role="group" aria-label={s.statusBar}>
      <span className="rc-sheet-status__save" role="status">{save}</span>
      {mode && <span className="rc-sheet-status__mode">{mode}</span>}
      {filter && <span className="rc-sheet-status__filter">{filter}</span>}
      {stats && stats.count > 0 && (
        <span className="rc-sheet-status__stats">
          {stats.nums > 0 && <>{s.sum}: <b>{fmt(stats.sum)}</b> · {s.avg}: <b>{fmt(stats.avg)}</b> · {s.min}: <b>{fmt(stats.min)}</b> · {s.max}: <b>{fmt(stats.max)}</b> · </>}
          {s.count}: <b>{stats.count}</b>
        </span>
      )}
      <span className="rc-sheet-status__zoom">{Math.round(zoom * 100)} %</span>
    </div>
  );
}

export function Modal({ title, onClose, children, footer, wide, anchor }: {
  title: string; onClose: () => void; children: ReactNode; footer?: ReactNode; wide?: boolean;
  /** Se abre junto a un botón (como menú desplegable) en lugar de en el centro; en el teléfono, como hoja inferior. */
  anchor?: { x: number; y: number } | null;
}) {
  const { t } = usePreferences();
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    // El foco entra al diálogo: al primer control o, si todavía no hay ninguno (por ejemplo, mientras carga), a «Cerrar».
    const box = ref.current;
    (box?.querySelector<HTMLElement>('.rc-sheet-modal__body input:not([disabled]), .rc-sheet-modal__body select:not([disabled]), .rc-sheet-modal__body button')
      ?? box?.querySelector<HTMLElement>('.rc-sheet-modal__head button'))?.focus();
    return () => prev?.focus?.();
  }, []);
  const trap = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === 'Escape') {
      e.stopPropagation();
      onClose();
      return;
    }
    if (e.key !== 'Tab') return;
    const items = [...e.currentTarget.querySelectorAll<HTMLElement>('button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea, [href]')];
    const first = items[0];
    const last = items[items.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last?.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first?.focus();
    }
  };
  return (
    <div className={`rc-sheet-modal${anchor ? ' rc-sheet-modal--anchored' : ''}`} role="presentation" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={ref} className={`rc-sheet-modal__box rc-glass rc-glass--strong${wide ? ' rc-sheet-modal__box--wide' : ''}`} role="dialog" aria-modal="true" aria-label={title} onKeyDown={trap}
        style={anchor ? { ['--pop-x' as string]: `${anchor.x}px`, ['--pop-y' as string]: `${anchor.y}px` } : undefined}>
        <div className="rc-sheet-modal__head">
          <h2 className="rc-card__title">{title}</h2>
          <button type="button" className="rc-sheet-tool" aria-label={t.sheets.close} onClick={onClose}><X size={16} /></button>
        </div>
        <div className="rc-sheet-modal__body">{children}</div>
        {footer && <div className="rc-sheet-modal__foot">{footer}</div>}
      </div>
    </div>
  );
}

export function PromptDialog({ label, initial, onOk, onClose }: { label: string; initial: string; onOk: (v: string) => void; onClose: () => void }) {
  const { t } = usePreferences();
  const [value, setValue] = useState(initial);
  return (
    <Modal title={label} onClose={onClose}>
      <form className="rc-form" onSubmit={(e) => { e.preventDefault(); onClose(); onOk(value); }}>
        <label className="sr-only" htmlFor="rc-prompt">{label}</label>
        <input id="rc-prompt" className="rc-input" value={value} onChange={(e) => setValue(e.target.value)} autoComplete="off" spellCheck={false}
          onFocus={(e) => e.currentTarget.select()} />
        <div className="rc-row">
          <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm">{t.sheets.apply}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{t.sheets.cancel}</button>
        </div>
      </form>
    </Modal>
  );
}
