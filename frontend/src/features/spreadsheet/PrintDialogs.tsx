import { useEffect, useId, useMemo, useRef, useState, type CSSProperties, type FormEvent } from 'react';
import { createPortal } from 'react-dom';
import { usePreferences } from '../../app/preferences';
import { ApiError } from '../../lib/api';
import { formatDate, interpolate } from '../../lib/format';
import { errorMessage } from '../auth/errors';
import { sheetsApi } from './api';
import { cellText } from './CellText';
import { Modal } from './Chrome';
import { DEFAULT_COL_WIDTH, DEFAULT_ROW_HEIGHT } from './layout';
import { turnedAlign } from './measure';
import { colLetters, parseRange, rectLabel } from './model/a1';
import { hiddenRowsOf } from './model/filter';
import { formatValue } from './model/numfmt';
import {
  codesToLabels, fullSetup, labelsToCodes, MARGIN_PRESETS, MAX_PRINT_CELLS, MAX_PRINT_PAGES, paginate, paperSize, parseSpan, printRange,
  PX_PER_IN, renderCodes, sizesOf, spanText, type CodeContext, type CodeLabels, type PageBox, type PageSetup, type Paper,
} from './model/print';
import { shownAxis, tableAt, tableLook, underTable } from './model/tables';
import type { Cell, CellStyle, CellValue, Op, OpsResult, Rect, SheetMeta, WorkbookSettings } from './model/types';

const BORDER: Record<string, string> = { thin: '1px solid', medium: '2px solid', thick: '3px solid', dashed: '1px dashed', dotted: '1px dotted', double: '3px double' };
const HEADING_W = 36;
const HEADING_H = 18;

/** Formato de una celda impresa (hoja clara: texto negro sobre blanco, como en Excel). */
function tdCss(s: CellStyle | null, v: CellValue | null, overflow: boolean): CSSProperties {
  const css: CSSProperties = {
    textAlign: s?.ha ?? turnedAlign(s) ?? (v?.t === 'n' ? 'right' : v?.t === 'b' || v?.t === 'e' ? 'center' : 'left'),
    verticalAlign: s?.va === 'top' ? 'top' : s?.va === 'middle' ? 'middle' : 'bottom',
    whiteSpace: s?.wr ? 'pre-wrap' : 'pre',
    overflow: overflow && !s?.wr && !s?.rot && !s?.vt && !s?.sh ? 'visible' : 'hidden',
  };
  if (!s) return css;
  if (s.b) css.fontWeight = 700;
  if (s.i) css.fontStyle = 'italic';
  const deco = [s.u ? 'underline' : '', s.s ? 'line-through' : ''].filter(Boolean).join(' ');
  if (deco) css.textDecoration = deco;
  if (s.u === 'double') css.textDecorationStyle = 'double';
  if (s.fc) css.color = s.fc;
  if (s.bg) css.background = s.bg;
  if (s.ff) css.fontFamily = `'${s.ff}', sans-serif`;
  if (s.fs) css.fontSize = `${s.fs}pt`;
  if (s.ind) css.paddingLeft = 4 + s.ind * 12;
  for (const [side, prop] of [['bt', 'borderTop'], ['bb', 'borderBottom'], ['bl', 'borderLeft'], ['br', 'borderRight']] as const) {
    const b = s[side];
    if (b) css[prop] = `${BORDER[b.s] ?? '1px solid'} ${b.c}`;
  }
  return css;
}

export type PrintJob = {
  book: string; sheet: SheetMeta; setup: PageSetup; scale: number; pages: PageBox[]; titleRows: number[]; titleCols: number[];
  settings: WorkbookSettings; getCell: (r: number, c: number) => Cell | undefined; printedAt: Date;
};

/** Una página tal como se imprime (en pulgadas reales; la vista previa la reduce). */
function PrintPage({ job, index, labels }: { job: PrintJob; index: number; labels: { page: string } }) {
  const { lang } = usePreferences();
  const { setup, sheet, scale } = job;
  const page = job.pages[index]!;
  const { w, h } = paperSize(setup);
  const m = setup.margins;
  const { width, height } = sizesOf(sheet, { col: DEFAULT_COL_WIDTH, row: DEFAULT_ROW_HEIGHT });
  const inRange = (a: number, [x, y]: [number, number]) => a >= x && a <= y;
  const rows = [
    ...(job.titleRows.length && page.rows[0] > job.titleRows[job.titleRows.length - 1]! ? job.titleRows : []),
    ...range(page.rows[0], page.rows[1]),
  ].filter((r) => height(r) > 0);
  const cols = [
    ...(job.titleCols.length && page.cols[0] > job.titleCols[job.titleCols.length - 1]! ? job.titleCols : []),
    ...range(page.cols[0], page.cols[1]),
  ].filter((c) => width(c) > 0);
  const rowSet = new Set(rows);
  const colSet = new Set(cols);
  // Las tablas se imprimen con su estilo tal como en Excel (el formato propio de la celda va encima).
  const tables = sheet.tables ?? [];
  const showing = { rows: shownAxis(hiddenRowsOf(sheet)), cols: shownAxis(sheet.hidden_cols), paint: 'paper' as const };
  const styleOf = (r: number, c: number, own: CellStyle | null) => {
    const table = tables.length ? tableAt(tables, r, c) : undefined;
    return table ? underTable(tableLook(table, r, c, showing), own) : own;
  };
  // Combinadas: la celda de arriba a la izquierda abarca las que se ven en esta página; las demás no se dibujan.
  const spans = new Map<string, { rs: number; cs: number }>();
  const covered = new Set<string>();
  for (const [r0, c0, r1, c1] of sheet.merges) {
    if (!rowSet.has(r0) || !colSet.has(c0)) continue;
    const rs = rows.filter((r) => r >= r0 && r <= r1).length;
    const cs = cols.filter((c) => c >= c0 && c <= c1).length;
    spans.set(`${r0}:${c0}`, { rs, cs });
    for (const r of rows) for (const c of cols) if (r >= r0 && r <= r1 && c >= c0 && c <= c1 && (r !== r0 || c !== c0)) covered.add(`${r}:${c}`);
  }
  const tableW = cols.reduce((a, c) => a + width(c), 0) + (setup.headings ? HEADING_W : 0);
  const tableH = rows.reduce((a, r) => a + height(r), 0) + (setup.headings ? HEADING_H : 0);
  const contentW = (w - m.left - m.right) * PX_PER_IN;
  const contentH = (h - m.top - m.bottom) * PX_PER_IN;
  const dx = setup.center_h ? Math.max(0, (contentW - tableW * scale) / 2) : 0;
  const dy = setup.center_v ? Math.max(0, (contentH - tableH * scale) / 2) : 0;
  const ctx: CodeContext = {
    page: index + 1, pages: job.pages.length, sheet: sheet.name, book: job.book,
    date: formatDate(job.printedAt, lang, { dateStyle: 'short' }), time: formatDate(job.printedAt, lang, { timeStyle: 'short' }),
  };
  const band = (hf: PageSetup['header'], edge: 'top' | 'bottom') => (hf.left || hf.center || hf.right) ? (
    <div className="rc-print-hf" style={{ [edge]: `${edge === 'top' ? m.header : m.footer}in`, left: `${m.left}in`, right: `${m.right}in` }}>
      <span>{renderCodes(hf.left, ctx)}</span><span>{renderCodes(hf.center, ctx)}</span><span>{renderCodes(hf.right, ctx)}</span>
    </div>
  ) : null;
  return (
    <section className="rc-print-page" style={{ width: `${w}in`, height: `${h}in` }} aria-label={interpolate(labels.page, { n: index + 1, total: job.pages.length })}>
      {band(setup.header, 'top')}
      <div className="rc-print-body" style={{ top: `${m.top}in`, left: `${m.left}in`, width: contentW, height: contentH }}>
        <table className={`rc-print-table${setup.gridlines ? ' has-grid' : ''}`}
          style={{ width: tableW, transform: `translate(${dx}px, ${dy}px) scale(${scale})` }}>
          <colgroup>
            {setup.headings && <col style={{ width: HEADING_W }} />}
            {cols.map((c) => <col key={c} style={{ width: width(c) }} />)}
          </colgroup>
          <tbody>
            {setup.headings && (
              <tr style={{ height: HEADING_H }}>
                <th />{cols.map((c) => <th key={c}>{colLetters(c)}</th>)}
              </tr>
            )}
            {rows.map((r, ri) => (
              <tr key={r} style={{ height: height(r) }}>
                {setup.headings && <th>{r + 1}</th>}
                {cols.map((c, i) => {
                  const k = `${r}:${c}`;
                  if (covered.has(k)) return null;
                  const cell = job.getCell(r, c);
                  const st = styleOf(r, c, cell?.s ?? null);
                  const span = spans.get(k);
                  const next = cols[i + 1];
                  const free = next === undefined || !job.getCell(r, next)?.v;
                  const text = cell?.v ? formatValue(cell.v, cell.s?.nf, job.settings) : '';
                  const tdW = cols.slice(i, i + (span?.cs ?? 1)).reduce((a, x) => a + width(x), 0);
                  const tdH = rows.slice(ri, ri + (span?.rs ?? 1)).reduce((a, x) => a + height(x), 0);
                  return (
                    <td key={c} rowSpan={span && span.rs > 1 ? span.rs : undefined} colSpan={span && span.cs > 1 ? span.cs : undefined}
                      style={tdCss(st, cell?.v ?? null, free && inRange(c, page.cols))}>
                      {text && cellText(text, st, { className: 'rc-print-text', zoom: 1, room: { w: tdW - 9 - (st?.ind ?? 0) * 12, h: tdH - 2 } })}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {band(setup.footer, 'bottom')}
    </section>
  );
}

function range(a: number, b: number): number[] {
  return Array.from({ length: Math.max(0, b - a + 1) }, (_, i) => a + i);
}

/**
 * Lo que manda a la impresora el navegador (o a «Guardar como PDF»): todas las páginas en su tamaño real. Fuera de la
 * impresión no se ve. Se quita sola al cerrar el diálogo de impresión.
 */
function PrintRoot({ job, labels, onDone }: { job: PrintJob; labels: { page: string }; onDone: () => void }) {
  const { w, h } = paperSize(job.setup);
  useEffect(() => {
    document.body.classList.add('rc-printing-sheet');
    const done = () => onDone();
    window.addEventListener('afterprint', done);
    const t = setTimeout(() => window.print(), 50); // deja que el navegador dibuje las páginas antes de imprimir
    return () => {
      clearTimeout(t);
      window.removeEventListener('afterprint', done);
      document.body.classList.remove('rc-printing-sheet');
    };
  }, [onDone]);
  return createPortal(
    <div className="rc-print-root" data-pages={job.pages.length}>
      <style>{`@page { size: ${w}in ${h}in; margin: 0; }`}</style>
      {job.pages.map((_, i) => <PrintPage key={i} job={job} index={i} labels={labels} />)}
    </div>,
    document.body,
  );
}

/** Archivo → Imprimir / Vista previa: las páginas como saldrán, con imprimir o guardar como PDF. */
export function PrintPreviewDialog({ workbookId, book, sheet, settings, ensure, getCell, canSetup, onSetup, onClose }: {
  workbookId: string; book: string; sheet: SheetMeta; settings: WorkbookSettings;
  ensure: (sheet: string, r: Rect) => Promise<void>; getCell: (sheet: string, r: number, c: number) => Cell | undefined;
  canSetup: boolean; onSetup: () => void; onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets;
  const [state, setState] = useState<{ kind: 'loading' } | { kind: 'empty' } | { kind: 'large' } | { kind: 'error'; text: string } | { kind: 'ready'; job: PrintJob }>({ kind: 'loading' });
  const [printing, setPrinting] = useState(false);
  const setup = useMemo(() => fullSetup(sheet.page_setup), [sheet.page_setup]);
  const boxRef = useRef<HTMLDivElement>(null);
  const [fit, setFit] = useState(0.5);

  useEffect(() => {
    let alive = true;
    (async () => {
      const probe = await sheetsApi.cells(workbookId, sheet.id, { r0: 0, c0: 0, r1: 0, c1: 0 });
      const rect = printRange(setup, probe.used);
      if (!alive) return;
      if (!rect) return setState({ kind: 'empty' });
      if ((rect.r1 - rect.r0 + 1) * (rect.c1 - rect.c0 + 1) > MAX_PRINT_CELLS) return setState({ kind: 'large' });
      await ensure(sheet.id, rect);
      const { width, height } = sizesOf(sheet, { col: DEFAULT_COL_WIDTH, row: DEFAULT_ROW_HEIGHT });
      const pg = paginate(setup, rect, width, height);
      if (!alive) return;
      if (pg.pages.length > MAX_PRINT_PAGES) return setState({ kind: 'large' });
      setState({
        kind: 'ready',
        job: { book, sheet, setup, scale: pg.scale, pages: pg.pages, titleRows: pg.titleRows, titleCols: pg.titleCols, settings, getCell: (r, c) => getCell(sheet.id, r, c), printedAt: new Date() },
      });
    })().catch((e: unknown) => alive && setState({ kind: 'error', text: e instanceof ApiError ? errorMessage(t, e) : String(e) }));
    return () => {
      alive = false;
    };
  }, [workbookId, sheet, setup, book, settings, ensure, getCell, t]);

  // La página de vista previa se reduce para caber a lo ancho del diálogo (también en el teléfono).
  useEffect(() => {
    const el = boxRef.current;
    if (!el) return;
    const measure = () => setFit(Math.min(0.75, Math.max(0.2, (el.clientWidth - 8) / (paperSize(setup).w * PX_PER_IN))));
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [setup, state.kind]);

  const { w, h } = paperSize(setup);
  const paperName = (s.paperNames as Record<Paper, string>)[setup.paper];
  const shown = state.kind === 'ready' ? state.job.pages.slice(0, 12) : [];
  return (
    <Modal title={s.printTitle} onClose={onClose}>
      <div className="rc-print-preview">
        {state.kind === 'loading' && <p className="rc-field__hint" role="status">{s.printPreparing}</p>}
        {state.kind === 'empty' && <p className="rc-field__hint" role="status">{s.printEmpty}</p>}
        {state.kind === 'large' && <p className="rc-form__error" role="alert">{interpolate(s.printTooLarge, { pages: MAX_PRINT_PAGES })}</p>}
        {state.kind === 'error' && <p className="rc-form__error" role="alert">{state.text}</p>}
        {state.kind === 'ready' && (
          <p className="rc-field__hint" role="status">
            {interpolate(s.printSummary, {
              pages: state.job.pages.length, paper: paperName,
              orientation: setup.orientation === 'landscape' ? s.landscape : s.portrait, scale: Math.round(state.job.scale * 100),
            })}
          </p>
        )}
        <div className="rc-row">
          <button type="button" className="rc-btn rc-btn--primary rc-btn--sm" disabled={state.kind !== 'ready' || printing} onClick={() => setPrinting(true)}>
            {s.printAction}
          </button>
          {canSetup && <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onSetup}>{s.pageSetupTitle}</button>}
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{s.close}</button>
        </div>
        <p className="rc-list__meta">{s.printPdfHint}</p>
        {/* Se desplaza con el teclado también (con el foco en la lista de páginas). */}
        <div ref={boxRef} className="rc-print-pages" role="region" aria-label={s.printTitle} tabIndex={0}>
          {state.kind === 'ready' && shown.map((_, i) => (
            <div key={i} className="rc-print-thumb" style={{ width: w * PX_PER_IN * fit, height: h * PX_PER_IN * fit }}>
              <div style={{ transform: `scale(${fit})`, transformOrigin: 'top left' }}>
                <PrintPage job={state.job} index={i} labels={{ page: s.printPageLabel }} />
              </div>
            </div>
          ))}
          {state.kind === 'ready' && state.job.pages.length > shown.length && (
            <p className="rc-list__meta">{interpolate(s.printMorePages, { n: state.job.pages.length - shown.length })}</p>
          )}
        </div>
      </div>
      {printing && state.kind === 'ready' && <PrintRoot job={state.job} labels={{ page: s.printPageLabel }} onDone={() => setPrinting(false)} />}
    </Modal>
  );
}

type Section = 'page' | 'margins' | 'headerFooter' | 'sheet';

/** Diseño de página → Configurar página: página, márgenes, encabezado y pie, y hoja (área, títulos, saltos). */
export function PageSetupDialog({ sheet, rect, section = 'page', save, onClose }: {
  sheet: SheetMeta; rect: Rect; section?: Section; save: (ops: Op[]) => Promise<OpsResult>; onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets;
  const ids = { tabs: useId() };
  const labels: CodeLabels = s.printCodes as CodeLabels;
  const initial = useMemo(() => fullSetup(sheet.page_setup), [sheet.page_setup]);
  const [tab, setTab] = useState<Section>(section);
  const [v, setV] = useState<PageSetup>(initial);
  const [hf, setHf] = useState(() => ({
    header: { left: codesToLabels(initial.header.left, labels), center: codesToLabels(initial.header.center, labels), right: codesToLabels(initial.header.right, labels) },
    footer: { left: codesToLabels(initial.footer.left, labels), center: codesToLabels(initial.footer.center, labels), right: codesToLabels(initial.footer.right, labels) },
  }));
  const [area, setArea] = useState(initial.print_area ? rectLabel({ r0: initial.print_area[0], c0: initial.print_area[1], r1: initial.print_area[2], c1: initial.print_area[3] }, sheet.row_count, sheet.col_count) : '');
  const [rowsText, setRowsText] = useState(spanText(initial.title_rows, 'rows'));
  const [colsText, setColsText] = useState(spanText(initial.title_cols, 'cols'));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const focused = useRef<{ band: 'header' | 'footer'; part: 'left' | 'center' | 'right'; el: HTMLInputElement } | null>(null);
  const cm = (inches: number) => Math.round(inches * 2.54 * 100) / 100;
  const errorText = (e: unknown) => (e instanceof ApiError ? ((s.errors as Record<string, string>)[e.code] ?? errorMessage(t, e)) : errorMessage(t, e));

  const setMargin = (key: keyof PageSetup['margins'], value: string) => {
    const n = Number(value.replace(',', '.'));
    if (!Number.isFinite(n) || n < 0) return;
    setV((p) => ({ ...p, margins: { ...p.margins, [key]: Math.round((n / 2.54) * 1000) / 1000 } }));
  };
  const insertCode = (label: string) => {
    const f = focused.current;
    if (!f) return;
    const el = f.el;
    const at = el.selectionStart ?? el.value.length;
    const text = `${el.value.slice(0, at)}&[${label}]${el.value.slice(el.selectionEnd ?? at)}`;
    setHf((p) => ({ ...p, [f.band]: { ...p[f.band], [f.part]: text } }));
    requestAnimationFrame(() => {
      el.focus();
      const pos = at + label.length + 3;
      el.setSelectionRange(pos, pos);
    });
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (busy) return;
    const printArea = area.trim() ? parseRange(area, sheet.row_count, sheet.col_count) : null;
    if (area.trim() && !printArea) return setError(s.printAreaInvalid);
    const titleRows = rowsText.trim() ? parseSpan(rowsText, 'rows') : null;
    const titleCols = colsText.trim() ? parseSpan(colsText, 'cols') : null;
    if ((rowsText.trim() && !titleRows) || (colsText.trim() && !titleCols)) return setError(s.printTitlesInvalid);
    const setup: PageSetup = {
      ...v,
      print_area: printArea ? [printArea.r0, printArea.c0, printArea.r1, printArea.c1] : null,
      title_rows: titleRows, title_cols: titleCols,
      header: { left: labelsToCodes(hf.header.left, labels), center: labelsToCodes(hf.header.center, labels), right: labelsToCodes(hf.header.right, labels) },
      footer: { left: labelsToCodes(hf.footer.left, labels), center: labelsToCodes(hf.footer.center, labels), right: labelsToCodes(hf.footer.right, labels) },
    };
    setBusy(true);
    setError(null);
    try {
      await save([{ type: 'page_setup', sheet: sheet.id, setup }]);
      onClose();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const tabs: [Section, string][] = [['page', s.setupPage], ['margins', s.setupMargins], ['headerFooter', s.setupHeaderFooter], ['sheet', s.setupSheet]];
  const papers = Object.entries(s.paperNames as Record<Paper, string>) as [Paper, string][];
  return (
    <Modal title={s.pageSetupTitle} onClose={onClose}>
      <form className="rc-form rc-page-setup" onSubmit={(e) => void submit(e)} aria-busy={busy}>
        <div role="tablist" aria-label={s.pageSetupTitle} id={ids.tabs} className="rc-row rc-page-setup__tabs">
          {tabs.map(([key, label]) => (
            <button key={key} type="button" role="tab" aria-selected={tab === key} className={`rc-btn rc-btn--sm ${tab === key ? 'rc-btn--primary' : 'rc-btn--ghost'}`}
              onClick={() => setTab(key)}>{label}</button>
          ))}
        </div>
        {tab === 'page' && (
          <div role="tabpanel" aria-label={s.setupPage} className="rc-form">
            <fieldset className="rc-sheet-choices">
              <legend className="rc-field__label">{s.cmd.pageOrientation}</legend>
              {(['portrait', 'landscape'] as const).map((o) => (
                <label key={o} className={`rc-sheet-choice${v.orientation === o ? ' is-on' : ''}`}>
                  <input type="radio" name="orientation" checked={v.orientation === o} onChange={() => setV((p) => ({ ...p, orientation: o }))} />
                  <span><b>{o === 'portrait' ? s.portrait : s.landscape}</b></span>
                </label>
              ))}
            </fieldset>
            <label className="rc-field">
              <span className="rc-field__label">{s.cmd.paperSize}</span>
              <select className="rc-input" value={v.paper} onChange={(e) => setV((p) => ({ ...p, paper: e.target.value as Paper }))}>
                {papers.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
              </select>
            </label>
            <fieldset className="rc-sheet-choices">
              <legend className="rc-field__label">{s.cmd.scale}</legend>
              <label className={`rc-sheet-choice${!v.fit ? ' is-on' : ''}`}>
                <input type="radio" name="scaling" checked={!v.fit} onChange={() => setV((p) => ({ ...p, fit: false }))} />
                <span>
                  <b>{s.scaleTo}</b>
                  <input className="rc-input rc-page-setup__num" type="number" min={10} max={400} aria-label={s.scalePercent} value={v.scale}
                    onChange={(e) => setV((p) => ({ ...p, fit: false, scale: Math.min(400, Math.max(10, Math.round(Number(e.target.value) || 100))) }))} />
                </span>
              </label>
              <label className={`rc-sheet-choice${v.fit ? ' is-on' : ''}`}>
                <input type="radio" name="scaling" checked={v.fit} onChange={() => setV((p) => ({ ...p, fit: true }))} />
                <span>
                  <b>{s.cmd.fitToPage}</b>
                  <span className="rc-row">
                    <input className="rc-input rc-page-setup__num" type="number" min={0} max={100} aria-label={s.fitWide} value={v.fit_width}
                      onChange={(e) => setV((p) => ({ ...p, fit: true, fit_width: Math.min(100, Math.max(0, Math.round(Number(e.target.value) || 0))) }))} />
                    <span className="rc-list__meta">{s.fitWide}</span>
                    <input className="rc-input rc-page-setup__num" type="number" min={0} max={100} aria-label={s.fitTall} value={v.fit_height}
                      onChange={(e) => setV((p) => ({ ...p, fit: true, fit_height: Math.min(100, Math.max(0, Math.round(Number(e.target.value) || 0))) }))} />
                    <span className="rc-list__meta">{s.fitTall}</span>
                  </span>
                  <span className="rc-list__meta">{s.fitHint}</span>
                </span>
              </label>
            </fieldset>
          </div>
        )}
        {tab === 'margins' && (
          <div role="tabpanel" aria-label={s.setupMargins} className="rc-form">
            <div className="rc-row">
              {(['normal', 'wide', 'narrow'] as const).map((k) => (
                <button key={k} type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={() => setV((p) => ({ ...p, margins: MARGIN_PRESETS[k] }))}>
                  {(s.marginPresets as Record<string, string>)[k]}
                </button>
              ))}
            </div>
            <div className="rc-page-setup__grid">
              {(['top', 'bottom', 'left', 'right', 'header', 'footer'] as const).map((k) => (
                <label key={k} className="rc-field">
                  <span className="rc-field__label">{(s.marginNames as Record<string, string>)[k]} (cm)</span>
                  <input className="rc-input" type="number" min={0} step={0.1} value={cm(v.margins[k])} onChange={(e) => setMargin(k, e.target.value)} />
                </label>
              ))}
            </div>
            <label className="rc-check"><input type="checkbox" checked={v.center_h} onChange={(e) => setV((p) => ({ ...p, center_h: e.target.checked }))} /> {s.centerH}</label>
            <label className="rc-check"><input type="checkbox" checked={v.center_v} onChange={(e) => setV((p) => ({ ...p, center_v: e.target.checked }))} /> {s.centerV}</label>
          </div>
        )}
        {tab === 'headerFooter' && (
          <div role="tabpanel" aria-label={s.setupHeaderFooter} className="rc-form">
            {(['header', 'footer'] as const).map((band) => (
              <fieldset key={band} className="rc-page-setup__band">
                <legend className="rc-field__label">{band === 'header' ? s.cmd.header : s.cmd.footer}</legend>
                <div className="rc-page-setup__grid">
                  {(['left', 'center', 'right'] as const).map((part) => (
                    <label key={part} className="rc-field">
                      <span className="rc-field__label">{(s.bandParts as Record<string, string>)[part]}</span>
                      <input className="rc-input" value={hf[band][part]} maxLength={200}
                        onFocus={(e) => { focused.current = { band, part, el: e.currentTarget }; }}
                        onChange={(e) => setHf((p) => ({ ...p, [band]: { ...p[band], [part]: e.target.value } }))} />
                    </label>
                  ))}
                </div>
              </fieldset>
            ))}
            <div className="rc-row rc-page-setup__codes" aria-label={s.insertCode}>
              {(Object.keys(labels) as (keyof CodeLabels)[]).map((k) => (
                <button key={k} type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onPointerDown={(e) => e.preventDefault()} onClick={() => insertCode(labels[k])}>
                  {labels[k]}
                </button>
              ))}
            </div>
            <p className="rc-list__meta">{s.codesHint}</p>
          </div>
        )}
        {tab === 'sheet' && (
          <div role="tabpanel" aria-label={s.setupSheet} className="rc-form">
            <label className="rc-field">
              <span className="rc-field__label">{s.cmd.printArea}</span>
              <span className="rc-row">
                <input className="rc-input" value={area} placeholder="A1:F40" onChange={(e) => setArea(e.target.value)} />
                <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={() => setArea(rectLabel(rect, sheet.row_count, sheet.col_count))}>{s.useSelection}</button>
                <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={() => setArea('')}>{s.clearArea}</button>
              </span>
            </label>
            <label className="rc-field">
              <span className="rc-field__label">{s.titleRows}</span>
              <input className="rc-input" value={rowsText} placeholder="1:1" onChange={(e) => setRowsText(e.target.value)} />
            </label>
            <label className="rc-field">
              <span className="rc-field__label">{s.titleCols}</span>
              <input className="rc-input" value={colsText} placeholder="A:A" onChange={(e) => setColsText(e.target.value)} />
            </label>
            <label className="rc-check"><input type="checkbox" checked={v.gridlines} onChange={(e) => setV((p) => ({ ...p, gridlines: e.target.checked }))} /> {s.printGridlines}</label>
            <label className="rc-check"><input type="checkbox" checked={v.headings} onChange={(e) => setV((p) => ({ ...p, headings: e.target.checked }))} /> {s.printHeadings}</label>
            <p className="rc-list__meta">{interpolate(s.breaksCount, { n: v.row_breaks.length + v.col_breaks.length })}</p>
            {v.row_breaks.length + v.col_breaks.length > 0 && (
              <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={() => setV((p) => ({ ...p, row_breaks: [], col_breaks: [] }))}>{s.clearBreaks}</button>
            )}
          </div>
        )}
        {error && <p className="rc-form__error" role="alert">{error}</p>}
        <div className="rc-row">
          <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm" disabled={busy}>{s.nameSave}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{s.cancel}</button>
        </div>
      </form>
    </Modal>
  );
}
