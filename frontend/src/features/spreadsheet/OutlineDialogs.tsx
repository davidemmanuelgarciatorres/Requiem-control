import { useId, useState } from 'react';
import { usePreferences } from '../../app/preferences';
import { interpolate } from '../../lib/format';
import { Modal } from './Chrome';
import { SUBTOTAL_FNS, type OutlineAxis, type SubtotalSpec } from './model/outline';

/** Datos → Agrupar / Desagrupar sin filas ni columnas completas seleccionadas: como Excel, pregunta si son las filas o
 * las columnas de la selección. */
export function GroupDialog({ mode, cells, onChoose, onClose }: {
  mode: 'group' | 'ungroup';
  /** Las celdas elegidas, escritas como en el cuadro de nombres (B2:C3). */
  cells: string;
  onChoose: (axis: OutlineAxis) => void;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.outline;
  const name = useId();
  const [axis, setAxis] = useState<OutlineAxis>('row');
  const title = mode === 'group' ? s.groupTitle : s.ungroupTitle;
  return (
    <Modal title={title} onClose={onClose}>
      <form className="rc-form" onSubmit={(e) => { e.preventDefault(); onChoose(axis); }}>
        <p>{interpolate(s.cells, { ref: cells })}</p>
        <fieldset className="rc-sheet-sort__lists">
          <legend className="sr-only">{title}</legend>
          {(['row', 'col'] as const).map((a) => (
            <label key={a} className="rc-sheet-check">
              <input type="radio" name={name} checked={axis === a} onChange={() => setAxis(a)} />
              {a === 'row' ? s.rows : s.cols}
            </label>
          ))}
        </fieldset>
        <div className="rc-row">
          <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm">{s.ok}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{t.sheets.cancel}</button>
        </div>
      </form>
    </Modal>
  );
}

/** Datos → Configuración del esquema: dónde van las filas y columnas de resumen (cambia de lado los botones). */
export function OutlineSettingsDialog({ below, right, onSave, onClose }: {
  below: boolean;
  right: boolean;
  onSave: (below: boolean, right: boolean) => void;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.outline;
  const [b, setB] = useState(below);
  const [r, setR] = useState(right);
  return (
    <Modal title={s.settingsTitle} onClose={onClose}>
      <form className="rc-form" onSubmit={(e) => { e.preventDefault(); onSave(b, r); }}>
        <fieldset className="rc-sheet-sort__lists">
          <legend className="rc-field__label">{s.direction}</legend>
          <label className="rc-sheet-check"><input type="checkbox" checked={b} onChange={(e) => setB(e.target.checked)} />{s.below}</label>
          <label className="rc-sheet-check"><input type="checkbox" checked={r} onChange={(e) => setR(e.target.checked)} />{s.right}</label>
        </fieldset>
        <div className="rc-row">
          <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm">{s.ok}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{t.sheets.cancel}</button>
        </div>
      </form>
    </Modal>
  );
}

/** Datos → Subtotales, como el cuadro de Excel: en cada cambio de una columna, una fila con la función elegida para las
 * columnas marcadas, un total general y el esquema. «Quitar todos» quita las filas de subtotales de la lista. */
export function SubtotalDialog({ list, columns, initial, onApply, onRemove, onClose }: {
  /** La lista (con su fila de encabezados), escrita como en el cuadro de nombres. */
  list: string;
  /** Las columnas de la lista: su índice en la hoja y su encabezado. */
  columns: { index: number; name: string }[];
  initial: SubtotalSpec;
  onApply: (spec: SubtotalSpec) => void;
  onRemove: () => void;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.subtotal;
  const ids = { by: useId(), fn: useId(), error: useId() };
  const [spec, setSpec] = useState<SubtotalSpec>(initial);
  const [error, setError] = useState<string | null>(null);
  const set = (patch: Partial<SubtotalSpec>) => setSpec((x) => ({ ...x, ...patch }));
  const toggleCol = (c: number, on: boolean) => {
    setError(null);
    set({ cols: on ? [...spec.cols, c] : spec.cols.filter((x) => x !== c) });
  };
  return (
    <Modal title={s.title} onClose={onClose}>
      <form className="rc-form" onSubmit={(e) => {
        e.preventDefault();
        if (!spec.cols.length) return setError(s.pickColumn);
        onApply(spec);
      }}>
        <p>{interpolate(s.list, { ref: list })}</p>
        <label className="rc-field" htmlFor={ids.by}>
          <span className="rc-field__label">{s.by}</span>
          <select id={ids.by} className="rc-input" value={spec.by} onChange={(e) => set({ by: Number(e.target.value) })}>
            {columns.map((c) => <option key={c.index} value={c.index}>{c.name}</option>)}
          </select>
        </label>
        <label className="rc-field" htmlFor={ids.fn}>
          <span className="rc-field__label">{s.fn}</span>
          <select id={ids.fn} className="rc-input" value={spec.fn} onChange={(e) => set({ fn: Number(e.target.value) })}>
            {SUBTOTAL_FNS.map((f) => <option key={f.fn} value={f.fn}>{s.fns[f.key]}</option>)}
          </select>
        </label>
        <fieldset className="rc-sheet-sort__lists" aria-describedby={error ? ids.error : undefined}>
          <legend className="rc-field__label">{s.cols}</legend>
          <ul className="rc-sheet-filter__list">
            {columns.map((c) => (
              <li key={c.index}>
                <label className="rc-sheet-check">
                  <input type="checkbox" checked={spec.cols.includes(c.index)} onChange={(e) => toggleCol(c.index, e.target.checked)} />
                  <span className="rc-sheet-filter__text">{c.name}</span>
                </label>
              </li>
            ))}
          </ul>
        </fieldset>
        {error && <p id={ids.error} className="rc-form__error" role="alert">{error}</p>}
        <fieldset className="rc-sheet-sort__lists">
          <legend className="sr-only">{s.options}</legend>
          <label className="rc-sheet-check"><input type="checkbox" checked={spec.replace} onChange={(e) => set({ replace: e.target.checked })} />{s.replace}</label>
          <label className="rc-sheet-check"><input type="checkbox" checked={spec.pageBreaks} onChange={(e) => set({ pageBreaks: e.target.checked })} />{s.pageBreaks}</label>
          <label className="rc-sheet-check"><input type="checkbox" checked={spec.below} onChange={(e) => set({ below: e.target.checked })} />{s.below}</label>
        </fieldset>
        <div className="rc-row">
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm rc-sheet-subtotal__remove" onClick={onRemove}>{s.removeAll}</button>
          <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm">{s.ok}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{t.sheets.cancel}</button>
        </div>
      </form>
    </Modal>
  );
}
