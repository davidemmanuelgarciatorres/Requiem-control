import { useRef, useState, type ClipboardEvent } from 'react';
import { sheetsApi } from './api';
import { area, key, toList } from './model/a1';
import { parseHTML, parseTSV, toHTML, toTSV } from './model/clipboard';
import { captureRange, externalPaste, MAX_COPY, optimisticCells, type ClipCell, type PasteMode } from './model/paste';
import type { Cell, Op, OpsResult, Rect, SheetMeta, WorkbookSettings } from './model/types';

/** Lo copiado dentro de REQUIEM: al pegarlo, el servidor copia el rango completo (valores, fórmulas, formato). */
export type Clip = { id: string; sheet: string; rect: Rect; cut: boolean; text: string };

export type ClipboardMessages = {
  copyTooLarge: string; loadingSelection: string; clipboardWriteBlocked: string; clipboardBlocked: string; pasteNeedsCopy: string;
  /** Con varias áreas elegidas no se copia, corta ni pega (no se hace en una sola). */
  multiSelection: string;
  tooMany: string; cutSpecial: string;
};

type Deps = {
  workbookId: string;
  sheet: SheetMeta | undefined;
  rect: Rect;
  /** Hay varias áreas elegidas (Ctrl+clic o «Ir a especial»). */
  multi: boolean;
  settings: WorkbookSettings | undefined;
  readOnly: boolean;
  isLoaded: (sheet: string, r: Rect) => boolean;
  getCell: (sheet: string, r: number, c: number) => Cell | undefined;
  send: (ops: Op[], kind?: 'edit', optimistic?: { sheet: string; cells: Cell[] }) => Promise<OpsResult | null>;
  select: (r: Rect) => void;
  notify: (message: string) => void;
  msg: ClipboardMessages;
};

const isTextField = (t: EventTarget | null) => t instanceof HTMLElement && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable);

/** Dónde queda un pegado interno (mismas reglas que la operación `copy` del servidor). */
export function pasteTarget(src: Rect, sel: Rect, transpose: boolean, cut: boolean): Rect {
  const h = transpose ? src.c1 - src.c0 + 1 : src.r1 - src.r0 + 1;
  const w = transpose ? src.r1 - src.r0 + 1 : src.c1 - src.c0 + 1;
  const sr = sel.r1 - sel.r0 + 1;
  const sc = sel.c1 - sel.c0 + 1;
  const rows = !cut && sr % h === 0 ? sr : h;
  const cols = !cut && sc % w === 0 ? sc : w;
  return { r0: sel.r0, c0: sel.c0, r1: sel.r0 + rows - 1, c1: sel.c0 + cols - 1 };
}

const newId = () => (typeof crypto !== 'undefined' && 'randomUUID' in crypto ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`);

/** Copiar, cortar y pegar (teclado y menús), dentro de REQUIEM y con Excel, Google Sheets u otras aplicaciones. */
export function useClipboard(d: Deps) {
  const [clip, setClip] = useState<Clip | null>(null);
  const nextMode = useRef<PasteMode>('all'); // Ctrl+Shift+V: el siguiente pegado es «solo valores»

  const captureLoaded = (sheet: string, rect: Rect) => (d.isLoaded(sheet, rect) ? captureRange((r, c) => d.getCell(sheet, r, c), rect, d.settings ?? { locale: 'es-MX', decimal: '.' }) : null);

  const captureRemote = async (sheet: string, rect: Rect) => {
    const res = await sheetsApi.cells(d.workbookId, sheet, rect);
    if (res.truncated) return null;
    const m = new Map(res.cells.map((c) => [key(c.r, c.c), c]));
    return captureRange((r, c) => m.get(key(r, c)), rect, d.settings ?? { locale: 'es-MX', decimal: '.' });
  };

  const remember = (sheet: string, rect: Rect, cut: boolean, data: { rows: ClipCell[][]; formulas: boolean }) => {
    const id = newId();
    const text = toTSV(data.rows.map((r) => r.map((c) => c.text)));
    setClip({ id, sheet, rect, cut, text });
    return { text, html: toHTML(data.rows, id) };
  };

  /** Copiar desde un menú (sin evento del navegador): usa la API asíncrona del portapapeles. */
  const copy = async (cut: boolean) => {
    const { sheet, rect } = d;
    if (!sheet || (cut && d.readOnly)) return;
    if (d.multi) return d.notify(d.msg.multiSelection);
    if (area(rect) > MAX_COPY) return d.notify(d.msg.copyTooLarge);
    let data = captureLoaded(sheet.id, rect);
    if (!data) {
      d.notify(d.msg.loadingSelection);
      data = await captureRemote(sheet.id, rect).catch(() => null);
      if (!data) return d.notify(d.msg.copyTooLarge);
    }
    const { text, html } = remember(sheet.id, rect, cut, data);
    try {
      if (typeof ClipboardItem !== 'undefined' && navigator.clipboard?.write) {
        await navigator.clipboard.write([new ClipboardItem({ 'text/plain': new Blob([text], { type: 'text/plain' }), 'text/html': new Blob([html], { type: 'text/html' }) })]);
      } else await navigator.clipboard.writeText(text);
    } catch {
      d.notify(d.msg.clipboardWriteBlocked);
    }
  };

  const onCopyEvent = (e: ClipboardEvent<HTMLElement>, cut: boolean) => {
    if (isTextField(e.target) || !d.sheet) return;
    e.preventDefault();
    if (cut && d.readOnly) return;
    if (d.multi) return d.notify(d.msg.multiSelection);
    if (area(d.rect) > MAX_COPY) return d.notify(d.msg.copyTooLarge);
    const data = captureLoaded(d.sheet.id, d.rect);
    if (!data) return void copy(cut); // falta cargar parte de la selección: se copia al llegar
    const { text, html } = remember(d.sheet.id, d.rect, cut, data);
    e.clipboardData.setData('text/plain', text);
    e.clipboardData.setData('text/html', html);
  };

  const pasteInternal = (c: Clip, mode: PasteMode) => {
    const { sheet, rect } = d;
    if (!sheet) return;
    if (c.cut && mode !== 'all') return d.notify(d.msg.cutSpecial);
    const what = mode === 'values' ? 'values' : mode === 'formats' ? 'formats' : 'all';
    const transpose = mode === 'transposed';
    const target = pasteTarget(c.rect, rect, transpose, c.cut);
    if (area(target) > MAX_COPY) return d.notify(d.msg.tooMany);
    void d.send([{ type: 'copy', sheet: sheet.id, src_sheet: c.sheet, src: toList(c.rect), dst: toList(rect), what, transpose, cut: c.cut }]).then((res) => {
      if (!res) return;
      d.select(target);
    });
    if (c.cut) setClip(null);
  };

  const pasteExternal = (html: string, text: string, mode: PasteMode) => {
    const { sheet, rect } = d;
    if (!sheet) return;
    const table = html ? parseHTML(html) : null;
    if (mode === 'formats' && !table) return d.notify(d.msg.pasteNeedsCopy);
    let rows: ClipCell[][] = table ?? parseTSV(text).map((r) => r.map((v) => ({ text: v, style: null })));
    const width = Math.max(0, ...rows.map((r) => r.length));
    if (!rows.length || width === 0 || (!table && !text)) return;
    // Un solo valor sobre una selección: llena toda la selección (como Excel).
    const first = rows[0]?.[0];
    if (rows.length === 1 && width === 1 && first && area(rect) > 1 && area(rect) <= MAX_COPY) {
      rows = Array.from({ length: rect.r1 - rect.r0 + 1 }, () => Array.from({ length: rect.c1 - rect.c0 + 1 }, () => first));
    }
    if (rows.length * Math.max(...rows.map((r) => r.length)) > MAX_COPY) return d.notify(d.msg.tooMany);
    const { cells, rect: target } = externalPaste(rows, { r: rect.r0, c: rect.c0 }, mode, !!table);
    if (!cells.length) return;
    const optimistic = cells.length <= 5000 ? { sheet: sheet.id, cells: optimisticCells(cells, (r, c) => d.getCell(sheet.id, r, c)) } : undefined;
    void d.send([{ type: 'set_cells', sheet: sheet.id, cells }], 'edit', optimistic).then((res) => res && d.select(target));
  };

  const onPasteEvent = (e: ClipboardEvent<HTMLElement>) => {
    if (isTextField(e.target)) return;
    e.preventDefault();
    const mode = nextMode.current;
    nextMode.current = 'all';
    if (d.readOnly || !d.sheet) return;
    if (d.multi) return d.notify(d.msg.multiSelection);
    const html = e.clipboardData.getData('text/html');
    const text = e.clipboardData.getData('text/plain');
    if (clip && (html.includes(`data-clip="${clip.id}"`) || (!html && text === clip.text))) pasteInternal(clip, mode);
    else pasteExternal(html, text, mode);
  };

  /** Pegar desde un menú: hay que pedir permiso para leer el portapapeles (el navegador lo pregunta). */
  const paste = async (mode: PasteMode) => {
    if (d.readOnly || !d.sheet) return;
    if (d.multi) return d.notify(d.msg.multiSelection);
    const text = navigator.clipboard?.readText ? await navigator.clipboard.readText().catch(() => null) : null;
    if (clip && (text === null || text === clip.text)) return pasteInternal(clip, mode);
    if (text === null) return d.notify(d.msg.clipboardBlocked);
    if (mode === 'formats') return d.notify(d.msg.pasteNeedsCopy);
    pasteExternal('', text, mode);
  };

  return {
    clip, clearClip: () => setClip(null), copy, paste,
    onCopy: (e: ClipboardEvent<HTMLElement>) => onCopyEvent(e, false),
    onCut: (e: ClipboardEvent<HTMLElement>) => onCopyEvent(e, true),
    onPaste: onPasteEvent,
    pasteValuesNext: () => {
      nextMode.current = 'values';
    },
  };
}
