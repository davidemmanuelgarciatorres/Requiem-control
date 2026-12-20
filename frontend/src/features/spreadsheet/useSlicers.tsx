/**
 * Las segmentaciones de datos en la página del libro: sus botones (los arma el servidor, GET /sheets/{id}/slicers, cada
 * vez que el libro cambia y la hoja tiene segmentaciones), qué pasa al hacer clic (un clic elige un elemento; con
 * «Selección múltiple» o Ctrl + clic se agrega o se quita; «Borrar filtro» muestra todo), los comandos (Insertar →
 * Segmentación de datos y la pestaña «Segmentación») y sus cuadros de diálogo. Elegir es una operación del libro
 * (`slicer_select`, con deshacer): el servidor guarda lo elegido en el filtro del campo o de la columna.
 */
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { usePreferences } from '../../app/preferences';
import { ApiError } from '../../lib/api';
import { interpolate } from '../../lib/format';
import { sheetsApi } from './api';
import type { SlicerCommand } from './commands';
import { ConfirmDialog } from './Dialogs';
import type { Pos } from './Grid';
import { rectLabel } from './model/a1';
import { newId, objectsOf, putOp, type Drawing, type SlicerDrawing } from './model/drawings';
import { pivotAt, pivotsOf } from './model/pivots';
import {
  pickKeys, selectOp, SLICER_DEFAULTS, SLICER_H, SLICER_W, slicerFields, slicerName, type SlicerData,
} from './model/slicers';
import { tableAt, tablesOf } from './model/tables';
import type { Op, OpsResult, SheetMeta } from './model/types';
import { SlicerInsertDialog, SlicerItemsDialog, SlicerSettingsDialog } from './SlicerDialogs';
import type { SlicerCtx, SlicerText } from './SlicerView';

const WAIT = 120; // varias revisiones seguidas piden una sola vez
const CASCADE = 24; // cada segmentación nueva va un poco más abajo y a la derecha que la anterior (como Excel)

type Store = { sheet: string; revision: number; data: Readonly<Record<string, SlicerData>> };
const EMPTY: Readonly<Record<string, SlicerData>> = {};

type Dialog =
  | { kind: 'insert'; target: { pivot: string } | { table: string }; fields: string[]; box: [number, number, number, number] }
  | { kind: 'settings' | 'items'; id: string }
  | { kind: 'replace'; id: string; keys: string[] | null; range: string }
  | null;

/** Lo que la hoja necesita de los objetos de dibujo para los comandos (se pasa al llamar: va después en la página). */
type DrawingsApi = { chosen: Drawing[]; insert: (objs: Drawing[]) => Promise<boolean> };

/** Los botones de las segmentaciones de la hoja activa; mientras llega la respuesta se siguen viendo los anteriores. */
function useSlicerData(workbookId: string, sheetId: string, has: boolean, revision: number | undefined) {
  const [store, setStore] = useState<Store>({ sheet: '', revision: -1, data: EMPTY });
  const asked = useRef<{ sheet: string; revision: number }>({ sheet: '', revision: -1 });
  useEffect(() => {
    if (!has || !sheetId || revision === undefined) return;
    if (asked.current.sheet === sheetId && asked.current.revision >= revision) return;
    const timer = setTimeout(() => {
      asked.current = { sheet: sheetId, revision };
      sheetsApi.slicers(workbookId, sheetId).then(
        (res) => setStore((prev) => (prev.sheet === sheetId && prev.revision > res.revision
          ? prev
          : { sheet: sheetId, revision: res.revision, data: Object.fromEntries(res.slicers.map((x) => [x.id, x])) })),
        () => {
          // Sin conexión o un error: se vuelve a pedir con el siguiente cambio.
          if (asked.current.sheet === sheetId && asked.current.revision === revision) asked.current = { sheet: sheetId, revision: -1 };
        },
      );
    }, WAIT);
    return () => clearTimeout(timer);
  }, [workbookId, sheetId, has, revision]);
  return store.sheet === sheetId ? store.data : EMPTY;
}

export function useSlicers(o: {
  workbookId: string;
  sheet: SheetMeta | undefined;
  revision: number | undefined;
  target: Pos;
  readOnly: boolean;
  send: (ops: Op[]) => Promise<OpsResult>;
  notify: (message: string) => void;
  describeError: (e: unknown) => string;
  focusGrid: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.slicers;
  const { workbookId, sheet, readOnly, send, notify, describeError } = o;
  const sheetId = sheet?.id ?? '';
  const rawObjects = sheet?.objects;
  const objects = useMemo(() => objectsOf(rawObjects), [rawObjects]);
  const slicers = useMemo(() => objects.filter((x): x is SlicerDrawing => x.kind === 'slicer'), [objects]);
  const data = useSlicerData(workbookId, sheetId, slicers.length > 0, o.revision);
  const [multi, setMulti] = useState<ReadonlySet<string>>(() => new Set());
  const [dialog, setDialog] = useState<Dialog>(null);
  const close = () => {
    setDialog(null);
    o.focusGrid();
  };

  /** Elige (o, con null, muestra todo). Si la tabla dinámica crecería sobre celdas con datos, pide confirmación. */
  const select = useCallback(
    (x: SlicerDrawing, keys: string[] | null, overwrite = false) => {
      if (!sheetId || readOnly) return;
      send([selectOp(sheetId, x.id, keys, overwrite)]).then(
        () => {
          if (keys === null) notify(interpolate(s.cleared, { name: x.caption || x.field }));
        },
        (e: unknown) => {
          if (e instanceof ApiError && e.code === 'sheet.pivot_not_empty' && !overwrite) {
            const r = Array.isArray(e.extra.range) ? (e.extra.range as number[]) : null;
            const range = r && r.length === 4 ? rectLabel({ r0: r[0]!, c0: r[1]!, r1: r[2]!, c1: r[3]! }, 1_048_576, 16_384) : '';
            setDialog({ kind: 'replace', id: x.id, keys, range });
            return;
          }
          notify(describeError(e));
        },
      );
    },
    [sheetId, readOnly, send, notify, describeError, s.cleared],
  );

  const text = useMemo<SlicerText>(
    () => ({ clear: s.clear, multi: s.multi, missingTarget: s.missingTarget, missingField: s.missingField, failed: s.failed, empty: s.empty }),
    [s],
  );
  const ctx = useMemo<SlicerCtx>(() => ({
    data, text, multi, readOnly,
    pick: (x, key, many) => {
      const keys = pickKeys(data[x.id]?.items ?? [], key, many);
      if (keys !== undefined) select(x, keys);
    },
    clear: (x) => select(x, null),
    toggleMulti: (x) => setMulti((prev) => {
      const next = new Set(prev);
      if (next.has(x.id)) next.delete(x.id);
      else next.add(x.id);
      return next;
    }),
  }), [data, text, multi, readOnly, select]);

  // ---- comandos

  const command = (id: SlicerCommand, dw: DrawingsApi) => {
    if (!sheet) return;
    if (id === 'slicers') {
      if (readOnly) return;
      // Como Excel: la segmentación es de la tabla dinámica o de la tabla donde está la celda activa.
      const p = pivotAt(sheet, o.target.r, o.target.c);
      const tb = p ? undefined : tableAt(tablesOf(sheet), o.target.r, o.target.c);
      if (!p && !tb) return notify(s.needTarget);
      const fields = p ? slicerFields({ pivot: p }) : slicerFields({ table: tb! });
      if (!fields.length) return notify(s.noFields);
      const box = p ? (p.range ?? [p.r, p.c, p.r, p.c]) : tb!.range;
      return setDialog({ kind: 'insert', target: p ? { pivot: p.id } : { table: tb!.name }, fields, box });
    }
    const one = dw.chosen.find((x): x is SlicerDrawing => x.kind === 'slicer');
    if (!one) return notify(s.needSlicer);
    if (id === 'slicerSettings') return readOnly ? undefined : setDialog({ kind: 'settings', id: one.id });
    if (id === 'slicerItems') return readOnly ? undefined : setDialog({ kind: 'items', id: one.id });
    if (id === 'slicerClear' && data[one.id]?.filtered) select(one, null);
  };

  /** Una segmentación por campo, a la derecha de su tabla dinámica o tabla, en cascada; quedan elegidas. */
  const insert = async (d: Extract<Dialog, { kind: 'insert' }>, chosen: string[], dw: DrawingsApi) => {
    if (!sheet) return;
    const names = objects.map((x) => x.name);
    const r = d.box[0];
    const c = Math.min(d.box[3] + 2, sheet.col_count - 1);
    const list: SlicerDrawing[] = chosen.map((field, i) => {
      const name = slicerName(names, field);
      names.push(name);
      return {
        id: newId(), name, alt: '', r, c, x: i * CASCADE, y: i * CASCADE, w: SLICER_W, h: SLICER_H, rot: 0, fh: false, fv: false, hidden: false,
        group: null, ...SLICER_DEFAULTS, pivot: 'pivot' in d.target ? d.target.pivot : null, table: 'table' in d.target ? d.target.table : null,
        field, kind: 'slicer',
      };
    });
    if (await dw.insert(list)) notify(interpolate(s.inserted, { n: list.length }));
  };

  // ---- lo que se dibuja

  const sourceText = (x: SlicerDrawing) => {
    const target = x.pivot
      ? interpolate(s.pivotOf, { name: pivotsOf(sheet).find((p) => p.id === x.pivot)?.name ?? x.pivot })
      : interpolate(s.tableOf, { name: x.table ?? '' });
    return interpolate(s.sourceOf, { target, field: x.field });
  };
  const ui = (dw: DrawingsApi): ReactNode => {
    const d = dialog;
    if (!d || !sheet) return null;
    if (d.kind === 'insert') return <SlicerInsertDialog fields={d.fields} onClose={close} save={(chosen) => insert(d, chosen, dw)} />;
    const x = slicers.find((y) => y.id === d.id);
    if (!x) return null;
    if (d.kind === 'settings') {
      return (
        <SlicerSettingsDialog slicer={x} source={sourceText(x)} describeError={describeError} onClose={close}
          save={async (patch) => {
            await send([putOp(sheet.id, [{ ...x, ...patch }])]);
            notify(interpolate(s.saved, { name: patch.name ?? x.name }));
          }} />
      );
    }
    if (d.kind === 'items') return <SlicerItemsDialog slicer={x} data={data[x.id]} onClose={close} save={(keys) => select(x, keys)} />;
    if (d.kind !== 'replace') return null;
    return (
      <ConfirmDialog message={interpolate(s.replaceConfirm, { range: d.range })} onClose={close} onOk={() => select(x, d.keys, true)} />
    );
  };

  return { ctx, command, ui };
}
