import { useId, useState } from 'react';
import { usePreferences } from '../../app/preferences';
import { interpolate } from '../../lib/format';
import { Modal } from './Chrome';
import type { ShiftChoice, ShiftMode } from './commands';

/** Inicio → Insertar celdas / Eliminar celdas, como el diálogo de Excel: hacia dónde se desplazan las demás celdas, o
 * filas o columnas completas. Empieza con lo que Excel propone según la forma de la selección. */
export function ShiftCellsDialog({ mode, cells, initial, onChoose, onClose }: {
  mode: ShiftMode;
  /** Las celdas elegidas, escritas como en el cuadro de nombres (B2:C3). */
  cells: string;
  initial: ShiftChoice;
  onChoose: (choice: ShiftChoice) => void;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.shiftCells;
  const name = useId();
  const [choice, setChoice] = useState<ShiftChoice>(initial);
  const title = mode === 'insert' ? s.insertTitle : s.deleteTitle;
  const options: ShiftChoice[] = mode === 'insert' ? ['right', 'down', 'row', 'col'] : ['left', 'up', 'row', 'col'];
  return (
    <Modal title={title} onClose={onClose}>
      <form className="rc-form" onSubmit={(e) => { e.preventDefault(); onChoose(choice); }}>
        <p>{interpolate(s.cells, { ref: cells })}</p>
        <fieldset className="rc-sheet-sort__lists">
          <legend className="sr-only">{title}</legend>
          {options.map((o) => (
            <label key={o} className="rc-sheet-check">
              <input type="radio" name={name} checked={choice === o} onChange={() => setChoice(o)} />
              {s[o]}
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
