import { useId, useState } from 'react';
import { usePreferences } from '../../app/preferences';
import { cellText } from './CellText';
import { Modal } from './Chrome';
import { turnedAlign } from './measure';
import type { CellStyle, StylePatch } from './model/types';

export type Orientation = 'none' | 'up45' | 'down45' | 'vertical' | 'up' | 'down' | 'custom';
const ANGLES = { none: 0, up45: 45, down45: -45, up: 90, down: -90 } as const;
const CHOICES: Orientation[] = ['none', 'up45', 'down45', 'vertical', 'up', 'down', 'custom'];

/** La orientación de un formato: una de las del botón de Excel o un ángulo propio. */
export function orientationOf(s: CellStyle | null | undefined): { choice: Orientation; degrees: number } {
  if (s?.vt) return { choice: 'vertical', degrees: 0 };
  const rot = s?.rot ?? 0;
  const preset = (Object.keys(ANGLES) as (keyof typeof ANGLES)[]).find((k) => ANGLES[k] === rot);
  return { choice: preset ?? 'custom', degrees: rot };
}

/** El cambio de formato de una orientación. Girado y vertical se quitan uno al otro: en Excel es una sola propiedad. */
export function orientationPatch(choice: Orientation, degrees: number): StylePatch {
  if (choice === 'vertical') return { vt: true, rot: null };
  const rot = choice === 'custom' ? degrees : ANGLES[choice];
  return { rot: rot || null, vt: null };
}

/**
 * Inicio → Orientación: las opciones del botón de Excel (ángulo ascendente o descendente, texto vertical, girar hacia
 * arriba o hacia abajo) y los grados de «Formato de celdas › Alineación» (de -90 a 90), con vista previa.
 */
export function OrientationDialog({ current, onApply, onClose }: {
  current: CellStyle | null | undefined;
  onApply: (patch: StylePatch) => void;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.orientation;
  const name = useId();
  const degreesId = useId();
  const hintId = useId();
  const start = orientationOf(current);
  const [choice, setChoice] = useState<Orientation>(start.choice);
  const [degrees, setDegrees] = useState(String(start.degrees));
  const n = Number(degrees.trim().replace('−', '-'));
  const valid = choice !== 'custom' || (degrees.trim() !== '' && Number.isInteger(n) && n >= -90 && n <= 90);
  const patch = valid ? orientationPatch(choice, n) : null;
  const sample: CellStyle = patch?.vt ? { vt: true } : patch?.rot ? { rot: patch.rot } : {};
  const align = turnedAlign(sample);
  return (
    <Modal title={t.sheets.cmd.orientation} onClose={onClose}>
      <form className="rc-form" noValidate onSubmit={(e) => {
        e.preventDefault();
        if (!patch) return;
        onApply(patch);
        onClose();
      }}>
        <div className="rc-sheet-orient">
          <fieldset className="rc-sheet-sort__lists">
            <legend className="sr-only">{t.sheets.cmd.orientation}</legend>
            {CHOICES.map((o) => (
              <label key={o} className="rc-sheet-check">
                <input type="radio" name={name} checked={choice === o} onChange={() => {
                  setChoice(o);
                  // Los grados muestran el ángulo de la opción elegida (como en «Formato de celdas»).
                  if (o !== 'custom') setDegrees(String(o === 'vertical' ? 0 : ANGLES[o]));
                }} />
                {s[o]}
              </label>
            ))}
          </fieldset>
          <figure className="rc-sheet-orient__preview">
            <div className="rc-sheet-orient__cell" style={{ justifyContent: align === 'right' ? 'flex-end' : align === 'left' ? 'flex-start' : 'center' }}>
              {cellText(s.sample, sample, { className: 'rc-cell__text', zoom: 1, room: { w: 132, h: 100 } })}
            </div>
            <figcaption className="rc-field__hint">{s.preview}</figcaption>
          </figure>
        </div>
        <label className="rc-field" htmlFor={degreesId}>
          <span className="rc-field__label">{s.degrees}</span>
          <input id={degreesId} className="rc-input" type="number" min={-90} max={90} step={1} inputMode="numeric" value={degrees}
            aria-invalid={!valid || undefined} aria-describedby={!valid ? hintId : undefined}
            onChange={(e) => { setDegrees(e.target.value); setChoice('custom'); }} />
        </label>
        {!valid && <p id={hintId} className="rc-form__error" role="alert">{s.invalid}</p>}
        <div className="rc-row">
          <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm" disabled={!valid}>{s.ok}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{t.sheets.cancel}</button>
        </div>
      </form>
    </Modal>
  );
}
