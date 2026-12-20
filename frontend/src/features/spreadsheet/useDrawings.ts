/**
 * Los objetos de dibujo de la hoja activa: cuáles están elegidos, lo que se arrastra (antes de guardarlo), el texto que
 * se escribe en una forma, el modo «Seleccionar objetos» o «dibujar una forma» y los cambios que se mandan al servidor
 * (cada uno es una operación que se puede deshacer). La cuadrícula los dibuja con DrawingLayer.
 */
import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import { interpolate } from '../../lib/format';
import { sheetsApi } from './api';
import type { ChartCtx } from './DrawingLayer';
import type { SlicerCtx } from './SlicerView';
import { axes, type Axis } from './layout';
import {
  aligned, boxOf, DEFAULT_FONT, deleteOp, duplicated, grouped, LINES, MAX_OBJECTS, newId, nextName, objectsOf, orderOp, placed, putOp, reordered, withGroups,
  type AlignMode, type Box, type ChartDrawing, type Drawing, type OrderMode, type ShapeDrawing, type ShapeName,
} from './model/drawings';
import { CHART_H, CHART_W, type ChartFields } from './model/charts';
import type { Op, OpsResult, SheetMeta } from './model/types';
import type { Pos } from './Grid';

export type DrawMode = null | { kind: 'select' } | { kind: 'draw'; shape: ShapeName; text: boolean };
export type FormatFocus = 'arrange' | 'alt' | 'elements' | 'colors';
export type DrawingPanel = null | { kind: 'format'; focus?: FormatFocus } | { kind: 'selection' };

export type DrawingLabels = {
  base: (o: Pick<Drawing, 'kind'> & { shape?: string }) => string;
  kind: (o: Drawing) => string;
  selected: (names: string[]) => string;
  tooMany: string;
  needTwo: string;
  needGroup: string;
  drawHint: string;
  selectHint: string;
};

/** Lo que la cuadrícula necesita para dibujar y mover los objetos. */
export type DrawingCtl = {
  sheet: string;
  objects: Drawing[];
  selected: ReadonlySet<string>;
  preview: Readonly<Record<string, Drawing>> | null;
  readOnly: boolean;
  editing: { id: string; value: string } | null;
  mode: DrawMode;
  announce: string;
  imageUrl: (image: string) => string;
  /** Elegir objetos: `toggle` (Ctrl o Mayús + clic) agrega o quita; los de un grupo van juntos. */
  select: (ids: string[], how?: 'replace' | 'toggle') => void;
  setPreview: (p: Record<string, Drawing> | null) => void;
  /** Guarda los objetos cambiados (mover, cambiar el tamaño, girar…). */
  commit: (objs: Drawing[]) => void;
  startEdit: (id: string, initial?: string) => void;
  setEditValue: (v: string) => void;
  endEdit: (save: boolean) => void;
  setMode: (m: DrawMode) => void;
  /** Termina de dibujar la forma del modo «dibujar» en esa caja (px con zoom), o con su tamaño normal en la celda activa. */
  drawIn: (box: Box | null, flips?: { fh: boolean; fv: boolean }) => void;
  /** Elige los objetos que quedan por completo dentro de la caja (Seleccionar objetos). */
  selectIn: (box: Box) => void;
  onKey: (e: KeyboardEvent<HTMLElement>) => boolean;
  menu: (x: number, y: number) => void;
  /** Abre el panel Formato del objeto elegido (doble clic en un gráfico). */
  format: () => void;
  chart: ChartCtx;
  slicer: SlicerCtx;
};

type Options = {
  workbookId: string;
  sheet: SheetMeta | undefined;
  zoom: number;
  readOnly: boolean;
  active: Pos;
  send: (ops: Op[]) => Promise<OpsResult>;
  notify: (m: string) => void;
  fail: (e: unknown) => void;
  onMenu: (x: number, y: number) => void;
  labels: DrawingLabels;
  chart: ChartCtx;
  slicer: SlicerCtx;
};

const FIT = { w: 480, h: 320 }; // tamaño máximo de una imagen al insertarla (px al 100 %)
const NUDGE_WAIT = 400; // las flechas mueven el objeto y se guarda al dejar de presionarlas

export function useDrawings(o: Options) {
  const { sheet, zoom, readOnly, send, notify, fail, labels } = o;
  const sheetId = sheet?.id ?? '';
  const objects = useMemo(() => objectsOf(sheet?.objects), [sheet?.objects]);
  const { rows, cols } = useMemo(() => (sheet ? axes(sheet, zoom) : { rows: null, cols: null }), [sheet, zoom]);
  const [selectedRaw, setSelected] = useState<{ sheet: string; ids: string[] }>({ sheet: '', ids: [] });
  const [preview, setPreview] = useState<Record<string, Drawing> | null>(null);
  // El modo y el texto que se escribe son de la hoja donde empezaron: al cambiar de hoja quedan sin efecto.
  const [editState, setEditState] = useState<{ sheet: string; e: { id: string; value: string } | null }>({ sheet: '', e: null });
  const [modeState, setModeState] = useState<{ sheet: string; m: DrawMode }>({ sheet: '', m: null });
  const editing = editState.sheet === sheetId ? editState.e : null;
  const mode = modeState.sheet === sheetId ? modeState.m : null;
  const setEditing = useCallback(
    (next: { id: string; value: string } | null | ((e: { id: string; value: string } | null) => { id: string; value: string } | null)) =>
      setEditState((prev) => ({ sheet: sheetId, e: typeof next === 'function' ? next(prev.sheet === sheetId ? prev.e : null) : next })),
    [sheetId],
  );
  const setModeRaw = useCallback(
    (next: DrawMode | ((m: DrawMode) => DrawMode)) =>
      setModeState((prev) => ({ sheet: sheetId, m: typeof next === 'function' ? next(prev.sheet === sheetId ? prev.m : null) : next })),
    [sheetId],
  );
  const [panel, setPanel] = useState<DrawingPanel>(null);
  const nudge = useRef<{ timer: ReturnType<typeof setTimeout> | null; objs: Record<string, Drawing> }>({ timer: null, objs: {} });

  // Lo elegido es de la hoja activa y solo de objetos que siguen existiendo (después de deshacer, por ejemplo).
  const selectedIds = useMemo(() => {
    if (selectedRaw.sheet !== sheetId) return [];
    const ids = new Set(objects.map((x) => x.id));
    return selectedRaw.ids.filter((x) => ids.has(x));
  }, [selectedRaw, sheetId, objects]);
  const selected = useMemo(() => new Set(selectedIds), [selectedIds]);
  const chosen = useMemo(() => objects.filter((x) => selected.has(x.id)), [objects, selected]);

  const select = useCallback(
    (ids: string[], how: 'replace' | 'toggle' = 'replace') => {
      const withMembers = withGroups(objects, ids);
      setSelected((prev) => {
        if (how === 'replace' || prev.sheet !== sheetId) return { sheet: sheetId, ids: withMembers };
        const cur = new Set(prev.ids);
        const off = withMembers.every((x) => cur.has(x));
        for (const x of withMembers) {
          if (off) cur.delete(x);
          else cur.add(x);
        }
        return { sheet: sheetId, ids: [...cur] };
      });
      if (ids.length) setModeRaw((m) => (m?.kind === 'select' ? m : null));
    },
    [objects, sheetId, setModeRaw],
  );

  const run = useCallback(
    (ops: Op[]) => send(ops).then(() => undefined, (e: unknown) => fail(e)),
    [send, fail],
  );

  const commit = useCallback(
    (objs: Drawing[]) => {
      if (!objs.length || readOnly) {
        setPreview(null);
        return;
      }
      // Lo arrastrado se sigue viendo donde quedó hasta que llega la respuesta (así no regresa un instante).
      setPreview(Object.fromEntries(objs.map((x) => [x.id, x])));
      void run([putOp(sheetId, objs)]).finally(() => setPreview(null));
    },
    [readOnly, run, sheetId],
  );

  /** Pone objetos nuevos en la hoja y los elige; true si se pusieron. */
  const insert = useCallback(
    (objs: Drawing[]): Promise<boolean> => {
      if (objects.length + objs.length > MAX_OBJECTS) {
        notify(interpolate(labels.tooMany, { n: MAX_OBJECTS }));
        return Promise.resolve(false);
      }
      return send([putOp(sheetId, objs)]).then(
        () => {
          setSelected({ sheet: sheetId, ids: objs.map((x) => x.id) });
          return true;
        },
        (e: unknown) => {
          fail(e);
          return false;
        },
      );
    },
    [objects.length, send, sheetId, notify, labels.tooMany, fail],
  );

  const base = useCallback(
    (kind: Drawing['kind'], shape?: string) => ({
      id: newId(), alt: '', x: 0, y: 0, rot: 0, fh: false, fv: false, hidden: false, group: null,
      name: nextName(objects, labels.base({ kind, shape })),
    }),
    [objects, labels],
  );

  // ---- insertar

  /** Una forma o un cuadro de texto: en la caja dibujada (px con zoom) o con su tamaño normal en la celda activa. */
  const drawIn = useCallback(
    (box: Box | null, flips?: { fh: boolean; fv: boolean }) => {
      const m = mode;
      if (m?.kind !== 'draw' || !rows || !cols || readOnly) return;
      setModeRaw(null);
      const line = LINES.has(m.shape);
      const at = box ?? {
        left: cols.start(o.active.c), top: rows.start(o.active.r),
        width: (m.text ? 160 : line ? 120 : 120) * zoom, height: (m.text ? 60 : line ? 0 : 80) * zoom,
      };
      const kind = m.text ? 'text' : 'shape';
      const obj: ShapeDrawing = {
        ...base(kind, m.shape), kind, shape: m.text ? 'rect' : m.shape, r: 0, c: 0, w: 1, h: 1,
        fill: m.text || line ? (m.text ? '#FFFFFF' : null) : '#4472C4', line: m.text ? '#8590A3' : line ? '#4472C4' : '#2F528F', lw: line ? 1.5 : 1, text: '',
        font: { ...DEFAULT_FONT, color: m.text ? '#000000' : '#FFFFFF', align: m.text ? 'left' : 'center', valign: m.text ? 'top' : 'middle' },
        fh: !!flips?.fh, fv: !!flips?.fv,
      };
      const out = placed(obj, at, rows, cols);
      if (line) out.h = Math.max(0.01, Math.round((at.height / zoom) * 100) / 100); // una línea puede ser horizontal o vertical
      if (line) out.w = Math.max(0.01, Math.round((at.width / zoom) * 100) / 100);
      void insert([out]).then(() => {
        if (m.text) setEditing({ id: out.id, value: '' });
      });
    },
    [mode, rows, cols, readOnly, o.active, zoom, base, insert, setEditing, setModeRaw],
  );

  const insertImage = useCallback(
    (file: File) => {
      if (!rows || !cols) return Promise.resolve();
      return sheetsApi.uploadImage(o.workbookId, file).then((img) => {
        const k = Math.min(1, FIT.w / img.width, FIT.h / img.height);
        const w = Math.max(1, Math.round(img.width * k));
        const h = Math.max(1, Math.round(img.height * k));
        const name = file.name.replace(/\.[^.]+$/, '').slice(0, 100);
        return insert([{ ...base('image'), kind: 'image', image: img.id, line: null, lw: 1, r: o.active.r, c: o.active.c, w, h, alt: name }]);
      }, (e: unknown) => fail(e));
    },
    [rows, cols, o.workbookId, o.active, base, insert, fail],
  );

  const insertIcon = useCallback(
    async (icon: string, svg: SVGSVGElement | null, fill = '#1F4E79') => {
      const image = await iconImage(o.workbookId, svg, fill);
      await insert([{ ...base('icon'), kind: 'icon', icon, fill, image, r: o.active.r, c: o.active.c, w: 96, h: 96 }]);
    },
    [o.workbookId, o.active, base, insert],
  );

  /** Insertar → Gráfico: con su tamaño normal, con la esquina en (r, c). */
  const insertChart = useCallback(
    (fields: ChartFields, at: Pos) =>
      insert([{ ...base('chart'), ...fields, kind: 'chart', r: at.r, c: at.c, w: CHART_W, h: CHART_H } satisfies ChartDrawing]),
    [base, insert],
  );

  /** Cambia el color de un ícono: se vuelve a dibujar su imagen (la que viaja en XLSX y ODS). */
  const recolorIcon = useCallback(
    async (obj: Drawing, fill: string, svg: SVGSVGElement | null) => {
      if (obj.kind !== 'icon') return;
      const image = await iconImage(o.workbookId, svg, fill);
      commit([{ ...obj, fill, image }]);
    },
    [o.workbookId, commit],
  );

  // ---- organizar

  const remove = useCallback(
    (ids: string[]) => {
      if (!ids.length || readOnly) return;
      setSelected({ sheet: sheetId, ids: [] });
      void run([deleteOp(sheetId, ids)]);
    },
    [readOnly, run, sheetId],
  );

  const order = useCallback(
    (how: OrderMode) => {
      if (!selectedIds.length || readOnly) return;
      const ids = reordered(objects, selectedIds, how);
      if (ids.join() !== objects.map((x) => x.id).join()) void run([orderOp(sheetId, ids)]);
    },
    [objects, selectedIds, readOnly, run, sheetId],
  );

  const align = useCallback(
    (how: AlignMode) => {
      if (!rows || !cols || readOnly) return;
      const need = how.startsWith('distribute') ? 3 : 2;
      if (chosen.length < need) {
        notify(labels.needTwo);
        return;
      }
      const moved = aligned(chosen.map((x) => ({ id: x.id, box: boxOf(x, rows, cols) })), how);
      const out = chosen.filter((x) => moved.has(x.id)).map((x) => placed(x, moved.get(x.id)!, rows, cols));
      const changed = out.filter((x, i) => x.r !== chosen[i]!.r || x.c !== chosen[i]!.c || x.x !== chosen[i]!.x || x.y !== chosen[i]!.y);
      if (changed.length) commit(changed);
    },
    [rows, cols, readOnly, chosen, notify, labels.needTwo, commit],
  );

  const group = useCallback(() => {
    if (readOnly) return;
    if (chosen.length < 2) {
      notify(labels.needTwo);
      return;
    }
    const next = grouped(objects, selectedIds, newId());
    if (!next) return;
    const members = next.filter((x) => selected.has(x.id));
    void run([putOp(sheetId, members), orderOp(sheetId, next.map((x) => x.id))]);
  }, [readOnly, chosen.length, notify, labels.needTwo, objects, selectedIds, selected, run, sheetId]);

  const ungroup = useCallback(() => {
    if (readOnly) return;
    const members = chosen.filter((x) => x.group);
    if (!members.length) {
      notify(labels.needGroup);
      return;
    }
    void run([putOp(sheetId, members.map((x) => ({ ...x, group: null })))]);
  }, [readOnly, chosen, notify, labels.needGroup, run, sheetId]);

  const transform = useCallback(
    (how: 'right' | 'left' | 'flipH' | 'flipV') => {
      const turnable = chosen.filter((x) => x.kind !== 'chart' && x.kind !== 'slicer'); // un gráfico no se gira ni se voltea (Excel tampoco)
      if (!turnable.length || readOnly) return;
      commit(turnable.map((x) => {
        if (how === 'flipH') return { ...x, fh: !x.fh };
        if (how === 'flipV') return { ...x, fv: !x.fv };
        let rot = x.rot + (how === 'right' ? 90 : -90);
        if (rot > 180) rot -= 360;
        if (rot <= -180) rot += 360;
        return { ...x, rot };
      }));
    },
    [chosen, readOnly, commit],
  );

  const duplicate = useCallback(() => {
    if (!chosen.length || readOnly || !rows || !cols) return;
    void insert(duplicated(objects, chosen, rows, cols));
  }, [chosen, readOnly, rows, cols, objects, insert]);

  const setHidden = useCallback(
    (ids: string[], hidden: boolean) => {
      const objs = objects.filter((x) => ids.includes(x.id) && x.hidden !== hidden).map((x) => ({ ...x, hidden }));
      if (objs.length && !readOnly) void run([putOp(sheetId, objs)]);
    },
    [objects, readOnly, run, sheetId],
  );

  const selectIn = useCallback(
    (box: Box) => {
      if (!rows || !cols) return;
      const inside = objects.filter((x) => {
        if (x.hidden) return false;
        const b = boxOf(x, rows, cols);
        return b.left >= box.left && b.top >= box.top && b.left + b.width <= box.left + box.width && b.top + b.height <= box.top + box.height;
      });
      setSelected({ sheet: sheetId, ids: withGroups(objects, inside.map((x) => x.id)) });
    },
    [rows, cols, objects, sheetId],
  );

  // ---- texto de una forma

  const startEdit = useCallback(
    (id: string, initial?: string) => {
      const obj = objects.find((x) => x.id === id);
      if (!obj || readOnly || (obj.kind !== 'shape' && obj.kind !== 'text') || LINES.has(obj.shape)) return;
      setSelected({ sheet: sheetId, ids: [id] });
      setEditing({ id, value: initial ?? obj.text });
    },
    [objects, readOnly, sheetId, setEditing],
  );
  const setEditValue = useCallback((value: string) => setEditing((e) => (e ? { ...e, value } : e)), [setEditing]);
  const endEdit = useCallback(
    (save: boolean) => {
      const ed = editing;
      setEditing(null);
      if (!ed || !save) return;
      const obj = objects.find((x) => x.id === ed.id);
      if (obj && (obj.kind === 'shape' || obj.kind === 'text') && obj.text !== ed.value) commit([{ ...obj, text: ed.value.slice(0, 5000) }]);
    },
    [editing, objects, commit, setEditing],
  );

  // ---- teclado (con objetos elegidos, la cuadrícula se los pasa primero)

  const flushNudge = useCallback(() => {
    const n = nudge.current;
    if (n.timer) clearTimeout(n.timer);
    n.timer = null;
    const objs = Object.values(n.objs);
    n.objs = {};
    if (objs.length) commit(objs);
  }, [commit]);

  const onKey = useCallback(
    (e: KeyboardEvent<HTMLElement>): boolean => {
      if (mode && e.key === 'Escape') {
        setModeRaw(null);
        return true;
      }
      if (mode?.kind === 'draw' && e.key === 'Enter') {
        drawIn(null);
        return true;
      }
      if (!chosen.length || !rows || !cols) return false;
      const ctrl = e.ctrlKey || e.metaKey;
      const k = e.key;
      if (k === 'Escape') {
        flushNudge();
        setSelected({ sheet: sheetId, ids: [] });
        return true;
      }
      if (k === 'Tab') {
        const visible = objects.filter((x) => !x.hidden);
        if (!visible.length) return true;
        const i = visible.findIndex((x) => x.id === chosen[chosen.length - 1]!.id);
        const next = visible[(i + (e.shiftKey ? -1 : 1) + visible.length) % visible.length]!;
        setSelected({ sheet: sheetId, ids: [next.id] });
        return true;
      }
      if (ctrl && k.toLowerCase() === 'a') {
        setSelected({ sheet: sheetId, ids: objects.filter((x) => !x.hidden).map((x) => x.id) });
        return true;
      }
      if (readOnly) return k.startsWith('Arrow') || k === 'Delete' || k === 'Backspace';
      if (k === 'Delete' || k === 'Backspace') {
        remove(selectedIds);
        return true;
      }
      if (ctrl && !e.shiftKey && k.toLowerCase() === 'd') {
        duplicate();
        return true;
      }
      if (ctrl && k.toLowerCase() === 'g') {
        if (e.shiftKey) ungroup();
        else group();
        return true;
      }
      if (e.altKey && (k === 'ArrowLeft' || k === 'ArrowRight')) {
        // Como Excel: Alt+← y Alt+→ giran 15°.
        const turnable = chosen.filter((x) => x.kind !== 'chart' && x.kind !== 'slicer');
        if (turnable.length) commit(turnable.map((x) => {
          let rot = x.rot + (k === 'ArrowRight' ? 15 : -15);
          if (rot > 180) rot -= 360;
          if (rot <= -180) rot += 360;
          return { ...x, rot };
        }));
        return true;
      }
      if (k.startsWith('Arrow') && !ctrl) {
        const step = (e.shiftKey ? 10 : 1) * zoom;
        const dx = k === 'ArrowLeft' ? -step : k === 'ArrowRight' ? step : 0;
        const dy = k === 'ArrowUp' ? -step : k === 'ArrowDown' ? step : 0;
        const n = nudge.current;
        for (const x of chosen) {
          const cur = n.objs[x.id] ?? x;
          const b = boxOf(cur, rows, cols);
          n.objs[x.id] = placed(cur, { ...b, left: Math.max(0, b.left + dx), top: Math.max(0, b.top + dy) }, rows, cols);
        }
        setPreview({ ...n.objs });
        if (n.timer) clearTimeout(n.timer);
        n.timer = setTimeout(flushNudge, NUDGE_WAIT);
        return true;
      }
      const one = chosen.length === 1 ? chosen[0]! : null;
      if (one && (k === 'Enter' || k === 'F2')) {
        startEdit(one.id);
        return true;
      }
      // Escribir con una forma elegida empieza a escribir su texto (como Excel).
      if (one && !ctrl && !e.altKey && k.length === 1 && (one.kind === 'shape' || one.kind === 'text') && !LINES.has(one.shape)) {
        startEdit(one.id, one.text + k);
        return true;
      }
      return ctrl ? false : k.length === 1;
    },
    [mode, drawIn, chosen, rows, cols, flushNudge, sheetId, objects, readOnly, remove, selectedIds, duplicate, ungroup, group, commit, zoom, startEdit, setModeRaw],
  );

  useEffect(() => () => {
    if (nudge.current.timer) clearTimeout(nudge.current.timer);
  }, []);

  const setMode = useCallback(
    (m: DrawMode) => {
      setModeRaw(m);
      if (m) {
        setEditing(null);
        notify(m.kind === 'select' ? labels.selectHint : labels.drawHint);
      }
    },
    [notify, labels.selectHint, labels.drawHint, setEditing, setModeRaw],
  );

  const announce = chosen.length ? labels.selected(chosen.map((x) => `${x.name} (${labels.kind(x)})`)) : '';
  const imageUrl = useCallback((image: string) => `/api/workbooks/${o.workbookId}/images/${image}`, [o.workbookId]);

  const ctl: DrawingCtl = {
    sheet: sheetId, objects, selected, preview, readOnly, editing, mode, announce, imageUrl, select, setPreview, commit, startEdit, setEditValue, endEdit,
    setMode, drawIn, selectIn, onKey, menu: o.onMenu, format: () => setPanel({ kind: 'format' }), chart: o.chart, slicer: o.slicer,
  };
  return {
    ctl, chosen, panel, setPanel, insert, insertImage, insertIcon, insertChart, recolorIcon, remove, order, align, group, ungroup, transform, duplicate, setHidden, rows, cols,
  };
}

export type Drawings = ReturnType<typeof useDrawings>;

/** Un ícono dibujado como PNG y subido al libro (para que viaje en XLSX y ODS). Sin lienzo (o si falla), null. */
async function iconImage(workbookId: string, svg: SVGSVGElement | null, fill: string): Promise<string | null> {
  const png = svg ? await iconPng(svg, fill) : null;
  if (!png) return null;
  try {
    const img = await sheetsApi.uploadImage(workbookId, new File([png], 'icon.png', { type: 'image/png' }));
    return img.id;
  } catch {
    return null;
  }
}

export async function iconPng(svg: SVGSVGElement, fill: string, size = 192): Promise<Blob | null> {
  try {
    const copy = svg.cloneNode(true) as SVGSVGElement;
    copy.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
    copy.setAttribute('width', String(size));
    copy.setAttribute('height', String(size));
    copy.setAttribute('stroke', fill);
    copy.setAttribute('color', fill);
    copy.removeAttribute('class');
    const text = new XMLSerializer().serializeToString(copy).replace(/currentColor/g, fill);
    const img = new Image();
    img.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(text)}`;
    await img.decode();
    const canvas = document.createElement('canvas');
    canvas.width = size;
    canvas.height = size;
    const g = canvas.getContext('2d');
    if (!g) return null;
    g.drawImage(img, 0, 0, size, size);
    return await new Promise<Blob | null>((resolve) => canvas.toBlob((b) => resolve(b), 'image/png'));
  } catch {
    return null;
  }
}

/** Abre el selector de archivos de imagen del dispositivo. */
export function pickImage(onFile: (f: File) => void) {
  const input = document.createElement('input');
  input.type = 'file';
  input.accept = 'image/png,image/jpeg,image/gif,image/webp,image/bmp';
  input.style.display = 'none';
  input.addEventListener('change', () => {
    const f = input.files?.[0];
    input.remove();
    if (f) onFile(f);
  });
  input.addEventListener('cancel', () => input.remove());
  document.body.appendChild(input);
  input.click();
}

export type { Axis };
