import { useEffect, useState } from 'react';
import { X } from 'lucide-react';
import { usePreferences } from '../../app/preferences';
import { interpolate } from '../../lib/format';
import { sheetsApi } from './api';
import { a1 } from './model/a1';
import { formatValue } from './model/numfmt';
import type { Op, OpsResult, Rect, SheetMeta, WorkbookSettings } from './model/types';
import { addWatches, MAX_WATCHES, removeWatches, watchKey, watchOp, type WatchItem } from './model/watches';

/**
 * Fórmulas → Ventana Inspección: un panel que no bloquea la hoja con las celdas que se vigilan en el libro (su hoja,
 * nombre, celda, valor y fórmula), al día con cada cambio. «Agregar inspección» suma las celdas seleccionadas y
 * «Eliminar inspección» quita las marcadas; los dos son cambios del libro, con deshacer.
 */
export function WatchPanel({ workbookId, revision, sheets, sheetId, rect, settings, readOnly, send, onGo, notify, describeError, onClose }: {
  workbookId: string;
  revision: number;
  sheets: SheetMeta[];
  sheetId: string;
  rect: Rect;
  settings: WorkbookSettings;
  readOnly: boolean;
  send: (ops: Op[]) => Promise<OpsResult>;
  onGo: (sheet: string, r: number, c: number) => void;
  notify: (message: string) => void;
  describeError: (e: unknown) => string;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.watch;
  const [items, setItems] = useState<WatchItem[] | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [error, setError] = useState<string | null>(null);
  const [failure, setFailure] = useState<unknown>(null); // al leer la lista: se describe al mostrarlo
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let live = true;
    sheetsApi.watches(workbookId).then((res) => {
      if (!live) return;
      setFailure(null);
      setItems(res.watches);
      setPicked((prev) => new Set(res.watches.map(watchKey).filter((k) => prev.has(k))));
    }, (e) => { if (live) setFailure(e); });
    return () => { live = false; };
  }, [workbookId, revision]);

  const run = (ops: Op[], message: string) => {
    setBusy(true);
    setError(null);
    send(ops).then(() => notify(message), (e) => setError(describeError(e))).finally(() => setBusy(false));
  };
  const add = () => {
    const sheet = sheets.find((x) => x.id === sheetId);
    if (!sheet) return;
    const current = sheet.watches ?? [];
    const next = addWatches(current, rect);
    if (!next) {
      setError(interpolate(s.tooMany, { n: MAX_WATCHES }));
      return;
    }
    if (next.length === current.length) return;
    run([watchOp(sheet.id, next)], interpolate(s.added, { n: next.length - current.length }));
  };
  const remove = () => {
    const chosen = (items ?? []).filter((w) => picked.has(watchKey(w)));
    if (!chosen.length) return;
    const ops = sheets.filter((sh) => chosen.some((w) => w.sheet === sh.id))
      .map((sh) => watchOp(sh.id, removeWatches(sh.watches ?? [], chosen.filter((w) => w.sheet === sh.id))));
    setPicked(new Set());
    run(ops, interpolate(s.removed, { n: chosen.length }));
  };
  const toggle = (key: string) => setPicked((prev) => {
    const next = new Set(prev);
    if (next.has(key)) next.delete(key);
    else next.add(key);
    return next;
  });

  return (
    <section className="rc-sheet-find rc-sheet-watch rc-glass rc-glass--strong" role="dialog" aria-modal="false" aria-labelledby="rc-watch-title" aria-busy={busy}
      onKeyDown={(e) => { if (e.key === 'Escape') { e.stopPropagation(); onClose(); } }}>
      <div className="rc-sheet-find__head">
        <h2 id="rc-watch-title" className="rc-card__title">{s.title}</h2>
        <button type="button" className="rc-sheet-tool" aria-label={t.sheets.close} onClick={onClose}><X size={16} /></button>
      </div>
      {!readOnly && (
        <div className="rc-sheet-find__actions rc-sheet-watch__actions">
          <button type="button" className="rc-btn rc-btn--primary rc-btn--sm" disabled={busy} onClick={add}>{s.add}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={busy || picked.size === 0} onClick={remove}>{s.remove}</button>
        </div>
      )}
      {(error || failure !== null) && <p className="rc-form__error" role="alert">{error ?? describeError(failure)}</p>}
      {items && items.length === 0 && <p className="rc-sheet-find__status">{s.empty}</p>}
      {items && items.length > 0 && (
        <div className="rc-sheet-watch__scroll">
          <table className="rc-sheet-watch__table">
            <caption className="sr-only">{s.list}</caption>
            <thead>
              <tr>
                {!readOnly && <th scope="col"><span className="sr-only">{s.remove}</span></th>}
                <th scope="col">{s.sheet}</th>
                <th scope="col">{s.name}</th>
                <th scope="col">{s.cell}</th>
                <th scope="col">{s.value}</th>
                <th scope="col">{s.formula}</th>
              </tr>
            </thead>
            <tbody>
              {items.map((w) => {
                const key = watchKey(w);
                const ref = a1(w.r, w.c);
                const formula = w.i?.startsWith('=') ? w.i : '';
                return (
                  <tr key={key} className={picked.has(key) ? 'is-picked' : undefined}>
                    {!readOnly && (
                      <td>
                        <input type="checkbox" checked={picked.has(key)} aria-label={`${w.sheet_name}!${ref}`} onChange={() => toggle(key)} />
                      </td>
                    )}
                    <td>{w.sheet_name}</td>
                    <td>{w.name ?? ''}</td>
                    <td>
                      <button type="button" className="rc-sheet-watch__go" aria-label={interpolate(s.go, { ref: `${w.sheet_name}!${ref}` })}
                        onClick={() => onGo(w.sheet, w.r, w.c)}>{ref}</button>
                    </td>
                    <td className="rc-sheet-watch__value">{formatValue(w.v, w.s?.nf, settings)}</td>
                    <td className="rc-sheet-watch__formula">{formula}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
