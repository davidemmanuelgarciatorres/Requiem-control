/**
 * Los datos de los gráficos de la hoja activa. Los lee y calcula el servidor (GET /sheets/{id}/charts) cada vez que
 * el libro cambia de revisión y la hoja tiene gráficos; mientras llega la respuesta se siguen viendo los anteriores.
 * `onTruncated` avisa una vez por hoja cuando los gráficos piden más celdas de las que se leen de una vez.
 */
import { useEffect, useRef, useState } from 'react';
import { sheetsApi } from './api';
import type { ChartData } from './model/charts';

const WAIT = 120; // varias revisiones seguidas (al escribir rápido) piden una sola vez

type Store = { sheet: string; revision: number; charts: Readonly<Record<string, ChartData>>; truncated: boolean };
const EMPTY: Readonly<Record<string, ChartData>> = {};

export function useChartData(workbookId: string, sheetId: string, hasCharts: boolean, revision: number | undefined, onTruncated?: () => void) {
  const [store, setStore] = useState<Store>({ sheet: '', revision: -1, charts: EMPTY, truncated: false });
  const asked = useRef<{ sheet: string; revision: number }>({ sheet: '', revision: -1 });
  const warn = useRef(onTruncated);
  const warned = useRef('');
  useEffect(() => {
    warn.current = onTruncated;
  });

  useEffect(() => {
    if (!hasCharts || !sheetId || revision === undefined) return;
    if (asked.current.sheet === sheetId && asked.current.revision >= revision) return;
    const timer = setTimeout(() => {
      asked.current = { sheet: sheetId, revision };
      sheetsApi.charts(workbookId, sheetId).then(
        (res) => {
          setStore((prev) => (prev.sheet === sheetId && prev.revision > res.revision
            ? prev
            : { sheet: sheetId, revision: res.revision, charts: res.charts, truncated: res.truncated }));
          if (res.truncated && warned.current !== sheetId) {
            warned.current = sheetId;
            warn.current?.();
          } else if (!res.truncated && warned.current === sheetId) warned.current = '';
        },
        () => {
          // Sin conexión o un error: se vuelve a pedir con el siguiente cambio.
          if (asked.current.sheet === sheetId && asked.current.revision === revision) asked.current = { sheet: sheetId, revision: -1 };
        },
      );
    }, WAIT);
    return () => clearTimeout(timer);
  }, [workbookId, sheetId, hasCharts, revision]);

  return { charts: store.sheet === sheetId ? store.charts : EMPTY, truncated: store.sheet === sheetId && store.truncated };
}
