import { useCallback, useEffect, useRef, useState } from 'react';
import { sheetsApi } from './api';
import { key } from './model/a1';
import type { CfMark } from './model/condformat';
import type { Rect } from './model/types';
import { BLOCK_COLS, BLOCK_ROWS } from './useWorkbook';

type Block = { revision: number; marks: Map<string, CfMark> };

const blockOf = (r: number, c: number) => `${Math.floor(r / BLOCK_ROWS)}:${Math.floor(c / BLOCK_COLS)}`;

function blockKeys(areas: readonly Rect[]): string[] {
  const out = new Set<string>();
  for (const a of areas) {
    for (let br = Math.floor(a.r0 / BLOCK_ROWS); br <= Math.floor(a.r1 / BLOCK_ROWS); br++) {
      for (let bc = Math.floor(a.c0 / BLOCK_COLS); bc <= Math.floor(a.c1 / BLOCK_COLS); bc++) out.add(`${br}:${bc}`);
    }
  }
  return [...out];
}

const sameAreas = (a: readonly Rect[], b: readonly Rect[]) =>
  a.length === b.length && a.every((x, i) => x.r0 === b[i]?.r0 && x.c0 === b[i]?.c0 && x.r1 === b[i]?.r1 && x.c1 === b[i]?.c1);

/**
 * Formato condicional de lo que se ve. El servidor calcula cómo queda cada celda (el formato que se suma, la barra de
 * datos y el icono) por bloques, como las celdas. Después de cada cambio del libro se vuelven a pedir los bloques que
 * se ven y, mientras llegan, se sigue mostrando lo anterior (sin parpadeo). Sin reglas en la hoja no se pide nada.
 *
 * `epoch` cambia cuando se vacía la caché de celdas (por ejemplo, al insertar filas): lo calculado antes ya no está en
 * su lugar y se olvida.
 */
export function useCondMarks(workbookId: string, sheetId: string, active: boolean, revision: number | undefined, epoch: number) {
  const store = useRef<{ owner: string; blocks: Map<string, Block> }>({ owner: '', blocks: new Map() });
  const flights = useRef(new Map<string, number>());
  const [areas, setAreas] = useState<Rect[]>([]);
  const [version, setVersion] = useState(0);
  const owner = `${sheetId}|${epoch}|${active ? 1 : 0}`;

  useEffect(() => {
    // Otra hoja, la caché de celdas se vació o la hoja se quedó sin reglas: lo calculado antes ya no vale.
    if (store.current.owner !== owner) {
      store.current = { owner, blocks: new Map() };
      flights.current = new Map();
    }
    if (!active || !sheetId || revision === undefined) return;
    const here = store.current;
    const flying = flights.current;
    for (const k of blockKeys(areas)) {
      const have = here.blocks.get(k);
      if ((have && have.revision >= revision) || (flying.get(k) ?? -1) >= revision) continue;
      flying.set(k, revision);
      const [br = 0, bc = 0] = k.split(':').map(Number);
      const rect = { r0: br * BLOCK_ROWS, c0: bc * BLOCK_COLS, r1: br * BLOCK_ROWS + BLOCK_ROWS - 1, c1: bc * BLOCK_COLS + BLOCK_COLS - 1 };
      sheetsApi.condMarks(workbookId, sheetId, rect).then(
        (res) => {
          if (store.current !== here) return; // la hoja cambió mientras tanto
          const prev = here.blocks.get(k);
          if (prev && prev.revision > res.revision) return;
          here.blocks.set(k, { revision: res.revision, marks: new Map(res.marks.map((m) => [key(m.r, m.c), m])) });
          setVersion((v) => v + 1);
        },
        () => undefined, // sin conexión o un error: se vuelve a pedir con el siguiente cambio
      ).finally(() => {
        if (flying.get(k) === revision) flying.delete(k);
      });
    }
  }, [workbookId, sheetId, active, revision, areas, owner]);

  /** La cuadrícula avisa qué se ve (la zona principal y las filas o columnas inmovilizadas). */
  const view = useCallback((next: Rect[]) => setAreas((prev) => (sameAreas(prev, next) ? prev : next)), []);

  const getMark = useCallback(
    (r: number, c: number): CfMark | undefined => {
      void version; // cambia cuando llegan marcas (para volver a dibujar)
      const here = store.current;
      return active && here.owner === owner ? here.blocks.get(blockOf(r, c))?.marks.get(key(r, c)) : undefined;
    },
    [active, owner, version],
  );

  return { view, getMark };
}
