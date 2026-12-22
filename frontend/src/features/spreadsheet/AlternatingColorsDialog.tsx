import { useId, useState } from 'react';
import { usePreferences } from '../../app/preferences';
import { Modal } from './Chrome';
import { a1, absRange, parseRange } from './model/a1';
import { BAND_PRESETS, type BandColors, type Banding } from './model/banding';
import type { Rect } from './model/types';

const KEYS: (keyof BandColors)[] = ['head', 'c1', 'c2', 'foot'];
const same = (a: BandColors, b: BandColors) => KEYS.every((k) => a[k].toUpperCase() === b[k].toUpperCase());
const rangeText = (r: Rect) => (r.r0 === r.r1 && r.c0 === r.c1 ? a1(r.r0, r.c0) : absRange(r).replace(/\$/g, ''));

/** Formato → Colores alternos (como en Hojas de cálculo de Google): el rango, si lleva encabezado o pie, un estilo
 * predeterminado o colores propios y la vista previa. Aplica (o quita) reglas de formato condicional; cada acción
 * devuelve el aviso si no se pudo (el cuadro sigue abierto y lo muestra) y cierra el cuadro cuando sale bien. */
export function AlternatingColorsDialog({ rect, rows, cols, has, apply, remove, onClose }: {
  rect: Rect;
  rows: number;
  cols: number;
  /** Si el rango ya tiene colores alternos (se pueden quitar). */
  has: boolean;
  apply: (b: Banding) => Promise<string | null>;
  remove: (rect: Rect) => Promise<string | null>;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.banding;
  const errorId = useId();
  const [range, setRange] = useState(rangeText(rect));
  const [header, setHeader] = useState(rect.r1 > rect.r0);
  const [footer, setFooter] = useState(false);
  const [colors, setColors] = useState<BandColors>(BAND_PRESETS[0]!);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const parsed = () => {
    const r = parseRange(range.trim(), rows, cols);
    if (!r) setError(s.badRange);
    return r;
  };
  const run = async (job: () => Promise<string | null>) => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      const problem = await job();
      if (problem) setError(problem);
      else onClose();
    } finally {
      setBusy(false);
    }
  };
  const submit = () => {
    const r = parsed();
    if (!r) return;
    if (r.r1 - r.r0 + 1 - (header ? 1 : 0) - (footer ? 1 : 0) < 1) return setError(s.tooSmall);
    void run(() => apply({ rect: r, header, footer, colors }));
  };
  const preview = (c: BandColors, withHead: boolean, withFoot: boolean) => [
    ...(withHead ? [c.head] : []), c.c1, c.c2, c.c1, ...(withFoot ? [c.foot] : []),
  ];

  return (
    <Modal title={s.title} onClose={onClose}>
      <form className="rc-form" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <label className="rc-field">
          <span className="rc-field__label">{s.range}</span>
          <input className="rc-input" value={range} autoComplete="off" spellCheck={false} aria-invalid={!!error}
            aria-describedby={error ? errorId : undefined} onChange={(e) => { setRange(e.target.value); setError(null); }} />
        </label>
        <div className="rc-row">
          <label className="rc-sheet-check"><input type="checkbox" checked={header} onChange={(e) => setHeader(e.target.checked)} />{s.header}</label>
          <label className="rc-sheet-check"><input type="checkbox" checked={footer} onChange={(e) => setFooter(e.target.checked)} />{s.footer}</label>
        </div>
        <fieldset className="rc-sheet-bands">
          <legend className="rc-field__label">{s.presets}</legend>
          <div className="rc-sheet-bands__presets">
            {BAND_PRESETS.map((p, i) => (
              <button key={i} type="button" className={`rc-sheet-bands__preset${same(p, colors) ? ' is-on' : ''}`}
                aria-pressed={same(p, colors)} aria-label={`${s.preset} ${i + 1}`} onClick={() => setColors(p)}>
                {preview(p, true, false).map((bg, j) => <span key={j} style={{ background: bg }} />)}
              </button>
            ))}
          </div>
        </fieldset>
        <fieldset className="rc-sheet-bands">
          <legend className="rc-field__label">{s.custom}</legend>
          <div className="rc-sheet-bands__colors">
            {KEYS.map((k) => (
              <label key={k} className="rc-sheet-bands__color">
                <input type="color" value={colors[k].toLowerCase()} disabled={(k === 'head' && !header) || (k === 'foot' && !footer)}
                  onChange={(e) => setColors({ ...colors, [k]: e.target.value.toUpperCase() })} />
                <span>{s[k]}</span>
              </label>
            ))}
          </div>
        </fieldset>
        <div className="rc-sheet-bands__preview" role="img" aria-label={s.preview}>
          {preview(colors, header, footer).map((bg, j) => <span key={j} style={{ background: bg }} />)}
        </div>
        {error && <p id={errorId} className="rc-form__error" role="alert">{error}</p>}
        <div className="rc-row">
          <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm" disabled={busy}>{s.apply}</button>
          {has && (
            <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={busy}
              onClick={() => { const r = parsed(); if (r) void run(() => remove(r)); }}>{s.remove}</button>
          )}
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{t.sheets.cancel}</button>
        </div>
      </form>
    </Modal>
  );
}
