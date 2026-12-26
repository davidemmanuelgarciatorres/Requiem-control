import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ApiError } from '../../lib/api';
import { sheetsApi } from './api';
import { key } from './model/a1';
import type { Cell, ImportIntoResult, ImportPlace, Op, OpsResult, Rect, SheetMeta, Workbook } from './model/types';

/** Bloques de lectura: la hoja nunca se descarga completa, solo lo que se ve (y un poco alrededor). */
export const BLOCK_ROWS = 100;
export const BLOCK_COLS = 26;
const NO_CELLS = new Map<string, Cell>();

/** Cuántos bloques de lectura cubre un rango (para no pedir miles de golpe). */
export const blockCount = (r: Rect) =>
  (Math.floor(r.r1 / BLOCK_ROWS) - Math.floor(r.r0 / BLOCK_ROWS) + 1) * (Math.floor(r.c1 / BLOCK_COLS) - Math.floor(r.c0 / BLOCK_COLS) + 1);

export type SaveState = 'saved' | 'saving' | 'offline' | 'error';
type Optimistic = { sheet: string; cells: Cell[] };
type Pending = {
  ops: Op[]; kind: 'edit' | 'undo' | 'redo'; resolve: (r: OpsResult | null) => void; optimistic?: Optimistic; shifting: boolean;
  /** Lo que mostraban las celdas antes del cambio optimista (para volver a mostrarlo si el servidor lo rechaza). */
  before?: (Cell | undefined)[];
  /** Para los diálogos: el error se entrega a quien envió el cambio (que lo muestra ahí) y no como aviso general. */
  fail?: (e: unknown) => void;
  /** Rechazos que explica quien hizo el cambio (p. ej. la validación de datos): si devuelve true, no es un error general
   * y las celdas vuelven a mostrar lo que tenían, sin volver a leer la hoja. */
  intercept?: (e: unknown) => boolean;
  /** Deshacer o rehacer pedido mientras viajaban otros cambios: las operaciones se toman de su pila cuando le toca el
   * turno (así se deshace lo último que se escribió y no lo anterior). */
  pick?: () => Op[] | undefined;
};

/** Operaciones que mueven celdas de lugar: mientras viajan no se aceptan otras ediciones (caerían en otra celda). Una
 * tabla sin encabezados, o mostrar su fila de encabezados o de totales, puede insertar una fila de celdas. */
export const isShifting = (ops: Op[]) =>
  ops.some((o) => /^(insert|delete)_(rows|cols|cells)$/.test(o.type) || (o.type === 'table_add' && o.header === false)
    || (o.type === 'table_update' && (o.header === true || o.totals === true)));

function blocksOf(r: Rect): [number, number][] {
  const out: [number, number][] = [];
  for (let br = Math.floor(r.r0 / BLOCK_ROWS); br <= Math.floor(r.r1 / BLOCK_ROWS); br++) {
    for (let bc = Math.floor(r.c0 / BLOCK_COLS); bc <= Math.floor(r.c1 / BLOCK_COLS); bc++) out.push([br, bc]);
  }
  return out;
}

/**
 * Estado de un libro abierto: metadatos, caché de celdas por hoja, cola de cambios (uno a la vez, con la revisión
 * conocida), deshacer/rehacer con las inversas que devuelve el servidor y recarga si hubo un conflicto.
 */
export function useWorkbook(id: string) {
  const [wb, setWb] = useState<Workbook | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [version, setVersion] = useState(0); // cambia cuando llegan celdas (para volver a dibujar)
  const [epoch, setEpoch] = useState(0); // cambia cuando se vacía la caché (hay que volver a pedir lo visible)
  const [save, setSave] = useState<SaveState>('saved');
  const [lastError, setLastError] = useState<unknown>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [shifting, setShifting] = useState(0);
  const cells = useRef(new Map<string, Map<string, Cell>>());
  const loaded = useRef(new Map<string, Set<string>>());
  const inflight = useRef(new Map<string, Promise<void>>());
  const pendingKeys = useRef(new Map<string, Map<string, number>>());
  const revision = useRef(0);
  const queue = useRef<Pending[]>([]);
  const busy = useRef(false);
  const undoStack = useRef<Op[][]>([]);
  const redoStack = useRef<Op[][]>([]);
  const [stacks, setStacks] = useState({ undo: 0, redo: 0 });

  const bump = () => setVersion((v) => v + 1);
  const syncStacks = () => setStacks({ undo: undoStack.current.length, redo: redoStack.current.length });

  const forget = useCallback((sheet?: string) => {
    if (sheet) {
      cells.current.delete(sheet);
      loaded.current.delete(sheet);
      for (const k of inflight.current.keys()) if (k.startsWith(`${sheet}|`)) inflight.current.delete(k);
    } else {
      cells.current.clear();
      loaded.current.clear();
      inflight.current.clear();
    }
    setEpoch((e) => e + 1);
  }, []);

  const [attempt, setAttempt] = useState(0);
  const takeFresh = useCallback(
    (fresh: Workbook) => {
      revision.current = fresh.revision;
      forget();
      setWb(fresh);
      setError(null);
      setLoadError(null);
      bump();
    },
    [forget],
  );

  useEffect(() => {
    let alive = true;
    sheetsApi.get(id).then(
      (fresh) => {
        if (alive) takeFresh(fresh);
      },
      (e: unknown) => {
        if (alive) setError(e);
      },
    );
    return () => {
      alive = false;
    };
  }, [id, attempt, takeFresh]);

  /** Vuelve a leer el libro del servidor (después de un conflicto o de un error de carga). */
  const reload = useCallback(() => setAttempt((a) => a + 1), []);

  const sheetCells = (sheet: string) => {
    let m = cells.current.get(sheet);
    if (!m) {
      m = new Map();
      cells.current.set(sheet, m);
    }
    return m;
  };

  const markPending = (o: Optimistic | undefined, delta: 1 | -1) => {
    if (!o) return;
    let m = pendingKeys.current.get(o.sheet);
    if (!m) {
      m = new Map();
      pendingKeys.current.set(o.sheet, m);
    }
    for (const c of o.cells) {
      const k = key(c.r, c.c);
      const n = (m.get(k) ?? 0) + delta;
      if (n > 0) m.set(k, n);
      else m.delete(k);
    }
  };

  /** Carga los bloques que cubren el rectángulo (los ya cargados no se piden otra vez) y espera a que lleguen. */
  const ensure = useCallback(
    (sheet: string, r: Rect): Promise<void> => {
      let done = loaded.current.get(sheet);
      if (!done) {
        done = new Set<string>();
        loaded.current.set(sheet, done);
      }
      const set = done;
      const waits: Promise<void>[] = [];
      for (const [br, bc] of blocksOf(r)) {
        const k = `${br}:${bc}`;
        if (set.has(k)) continue;
        const flight = `${sheet}|${k}`;
        let p = inflight.current.get(flight);
        if (!p) {
          const rect = { r0: br * BLOCK_ROWS, c0: bc * BLOCK_COLS, r1: br * BLOCK_ROWS + BLOCK_ROWS - 1, c1: bc * BLOCK_COLS + BLOCK_COLS - 1 };
          const fetchBlock = (retry: boolean): Promise<void> =>
            sheetsApi.cells(id, sheet, rect).then((res) => {
              // Si mientras tanto se aplicó un cambio nuestro, esta lectura puede ser anterior: se pide otra vez.
              if (res.revision < revision.current && retry) return fetchBlock(false);
              if (loaded.current.get(sheet) !== set) return; // la caché se vació mientras tanto: se descarta
              const m = sheetCells(sheet);
              const skip = pendingKeys.current.get(sheet);
              for (const c of res.cells) {
                const ck = key(c.r, c.c);
                if (!skip?.has(ck)) m.set(ck, c);
              }
              set.add(k);
              bump();
            });
          const started: Promise<void> = fetchBlock(true)
            .catch((e) => setLoadError(e))
            .finally(() => {
              if (inflight.current.get(flight) === started) inflight.current.delete(flight);
            });
          p = started;
          inflight.current.set(flight, p);
        }
        waits.push(p);
      }
      return Promise.all(waits).then(() => undefined);
    },
    [id],
  );

  const isLoaded = useCallback((sheet: string, r: Rect) => {
    const done = loaded.current.get(sheet);
    return !!done && blocksOf(r).every(([br, bc]) => done.has(`${br}:${bc}`));
  }, []);

  const getCell = useCallback((sheet: string, r: number, c: number): Cell | undefined => cells.current.get(sheet)?.get(key(r, c)), []);

  const apply = useCallback(
    (res: OpsResult) => {
      revision.current = res.revision;
      for (const c of res.cells) {
        const m = sheetCells(c.sheet);
        if (c.i === null && c.s === null) m.delete(key(c.r, c.c));
        else m.set(key(c.r, c.c), { r: c.r, c: c.c, i: c.i, v: c.v, s: c.s });
      }
      for (const s of res.refetch) forget(s);
      setWb((prev) => (prev ? { ...prev, revision: res.revision, sheets: res.sheets, names: res.names ?? prev.names, views: res.views ?? prev.views } : prev));
      bump();
    },
    [forget],
  );

  const pump = useCallback(async () => {
    if (busy.current) return;
    busy.current = true;
    for (let job = queue.current[0]; job; job = queue.current[0]) {
      if (job.pick) {
        const ops = job.pick();
        job.pick = undefined;
        if (!ops?.length) {
          queue.current.shift();
          if (job.shifting) setShifting((n) => n - 1);
          job.resolve(null);
          continue;
        }
        job.ops = ops;
      }
      setSave('saving');
      try {
        const res = await sheetsApi.ops(id, job.ops, revision.current, job.kind);
        apply(res);
        if (!res.inverse.length) {
          // Nada que deshacer (por ejemplo, un recálculo): no ocupa un lugar en la pila.
        } else if (job.kind === 'undo') redoStack.current.push(res.inverse);
        else {
          undoStack.current.push(res.inverse);
          if (job.kind === 'edit') redoStack.current = [];
        }
        if (undoStack.current.length > 100) undoStack.current.shift();
        syncStacks();
        queue.current.shift();
        markPending(job.optimistic, -1);
        if (job.shifting) setShifting((n) => n - 1);
        job.resolve(res);
        setSave('saved');
        setLastError(null);
      } catch (e) {
        if (e instanceof ApiError && e.status === 0) {
          // Sin conexión: se reintenta sin perder el cambio.
          setSave('offline');
          await new Promise((r) => setTimeout(r, 3000));
          continue;
        }
        queue.current.shift();
        markPending(job.optimistic, -1);
        if (job.shifting) setShifting((n) => n - 1);
        job.resolve(null);
        if (job.intercept?.(e)) {
          // El servidor no guardó nada: lo que se mostró al instante vuelve a como estaba (salvo las celdas que otro
          // cambio pendiente vuelve a escribir).
          const o = job.optimistic;
          if (o) {
            const m = sheetCells(o.sheet);
            const busyKeys = pendingKeys.current.get(o.sheet);
            o.cells.forEach((c, i) => {
              const k = key(c.r, c.c);
              if (busyKeys?.has(k)) return;
              const prev = job.before?.[i];
              if (prev) m.set(k, prev);
              else m.delete(k);
            });
            bump();
          }
          setSave('saved');
          continue;
        }
        if (job.fail) {
          job.fail(e);
          setSave('saved'); // no se perdió nada: el cambio no era válido y quien lo pidió lo explica
        } else {
          setLastError(e);
          setSave('error');
        }
        // Se descarta lo que se mostró de forma optimista: se vuelve a leer lo que de verdad guardó el servidor.
        if (!job.fail || job.optimistic) {
          forget();
          bump();
        }
        if (e instanceof ApiError && (e.code === 'workbook.conflict' || e.code === 'sheet.not_found')) {
          for (const j of queue.current) {
            markPending(j.optimistic, -1);
            // Quien espera la respuesta (un diálogo con `sendChecked`) se entera de que no se guardó; si no, esperaría
            // para siempre con el botón ocupado.
            if (j.fail) j.fail(e);
            else j.resolve(null);
          }
          queue.current = [];
          setShifting(0);
          undoStack.current = [];
          redoStack.current = [];
          syncStacks();
          if (e.code === 'workbook.conflict') setNotice('conflict');
          try {
            takeFresh(await sheetsApi.get(id));
          } catch (err) {
            setError(err);
          }
          setSave('saved');
        }
      }
    }
    busy.current = false;
  }, [apply, forget, id, takeFresh]);

  /** Envía un lote de operaciones; las celdas escritas se muestran al instante y se confirman con la respuesta. Con
   * `intercept`, quien envía puede explicar un rechazo (la validación de datos) en lugar del aviso general. */
  const send = useCallback(
    (ops: Op[], kind: Pending['kind'] = 'edit', optimistic?: Optimistic, intercept?: (e: unknown) => boolean) =>
      new Promise<OpsResult | null>((resolve) => {
        let before: (Cell | undefined)[] | undefined;
        if (optimistic) {
          const m = sheetCells(optimistic.sheet);
          before = optimistic.cells.map((c) => m.get(key(c.r, c.c)));
          for (const c of optimistic.cells) {
            if (c.i === null && c.s === null) m.delete(key(c.r, c.c));
            else m.set(key(c.r, c.c), c);
          }
          markPending(optimistic, 1);
          bump();
        }
        const shiftingOps = isShifting(ops);
        if (shiftingOps) setShifting((n) => n + 1);
        queue.current.push({ ops, kind, resolve, optimistic, before, shifting: shiftingOps, intercept });
        void pump();
      }),
    [pump],
  );

  /** Como `send`, pero el error vuelve a quien llama (los diálogos lo muestran junto al campo). */
  const sendChecked = useCallback(
    (ops: Op[]) =>
      new Promise<OpsResult>((resolve, reject) => {
        const shiftingOps = isShifting(ops);
        if (shiftingOps) setShifting((n) => n + 1);
        queue.current.push({ ops, kind: 'edit', resolve: (r) => r && resolve(r), fail: reject, shifting: shiftingOps });
        void pump();
      }),
    [pump],
  );

  /** Deshacer o rehacer. Si todavía viajan cambios, espera su turno en la cola: la inversa de lo último que se escribió
   * llega con su respuesta. Mientras tanto no se aceptan ediciones (podría mover celdas de lugar). */
  const step = useCallback(
    (kind: 'undo' | 'redo') => {
      const from = kind === 'undo' ? undoStack : redoStack;
      const take = () => {
        const ops = from.current.pop();
        syncStacks();
        return ops;
      };
      if (queue.current.length === 0) {
        const ops = take();
        if (ops && ops.length) void send(ops, kind);
        return;
      }
      setShifting((n) => n + 1);
      queue.current.push({ ops: [], kind, resolve: () => undefined, shifting: true, pick: take });
      void pump();
    },
    [pump, send],
  );
  const undo = useCallback(() => step('undo'), [step]);
  const redo = useCallback(() => step('redo'), [step]);

  /** Cambios que hace el servidor fuera de /ops (importar, aceptar una propuesta de la IA): espera a que se guarde lo
   * pendiente, bloquea la edición mientras llega y queda en «Deshacer» como cualquier cambio. El error vuelve a quien llama. */
  const applyRemote = useCallback(
    async <T extends OpsResult>(call: (revision: number) => Promise<T>): Promise<T> => {
      while (queue.current.length > 0) await new Promise((r) => setTimeout(r, 100));
      setShifting((n) => n + 1);
      setSave('saving');
      try {
        const res = await call(revision.current);
        apply(res);
        if (res.inverse.length) {
          undoStack.current.push(res.inverse);
          redoStack.current = [];
          if (undoStack.current.length > 100) undoStack.current.shift();
          syncStacks();
        }
        return res;
      } finally {
        setSave('saved');
        setShifting((n) => n - 1);
      }
    },
    [apply],
  );
  const importInto = useCallback(
    (file: File, place: ImportPlace): Promise<ImportIntoResult> => applyRemote((rev) => sheetsApi.importInto(id, file, place, rev)),
    [applyRemote, id],
  );

  const loadedCells = useCallback((sheet: string) => cells.current.get(sheet) ?? NO_CELLS, []);
  const pending = useCallback(() => queue.current.length, []);
  /** Espera a que se guarden los cambios pendientes (p. ej. antes de descargar). false si no se logra a tiempo. */
  const saved = useCallback(async (timeoutMs = 15_000) => {
    const until = Date.now() + timeoutMs;
    while (queue.current.length > 0) {
      if (Date.now() > until) return false;
      await new Promise((r) => setTimeout(r, 100));
    }
    return true;
  }, []);

  const sheets: SheetMeta[] = useMemo(() => [...(wb?.sheets ?? [])].sort((a, b) => a.position - b.position), [wb]);

  return {
    wb, setWb, error, sheets, version, epoch, save, lastError, loadError, notice, busy: shifting > 0,
    clearNotice: () => setNotice(null), clearError: () => setLastError(null),
    ensure, isLoaded, getCell, send, sendChecked, importInto, applyRemote, undo, redo, canUndo: stacks.undo > 0, canRedo: stacks.redo > 0, reload,
    pending, saved, loadedCells,
  };
}

export type WorkbookState = ReturnType<typeof useWorkbook>;
