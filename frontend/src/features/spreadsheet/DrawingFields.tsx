/**
 * Los campos de los paneles de formato (objetos de dibujo y gráficos): cada uno guarda al terminar de escribir (al
 * salir del campo o con Intro) o al cerrar el selector de color, para que cada cambio sea una sola operación.
 */
import { useEffect, useRef, useState } from 'react';

/** Un campo de color que guarda al cerrar el selector (no con cada paso del arrastre). */
export function ColorField({ label, value, disabled, onPick }: { label: string; value: string; disabled: boolean; onPick: (c: string) => void }) {
  const ref = useRef<HTMLInputElement>(null);
  const pick = useRef(onPick);
  useEffect(() => {
    pick.current = onPick;
  });
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const on = () => pick.current(el.value.toUpperCase());
    el.addEventListener('change', on);
    return () => el.removeEventListener('change', on);
  }, []);
  return (
    <label className="rc-draw-format__color">
      <span>{label}</span>
      <input ref={ref} type="color" defaultValue={value} key={value} disabled={disabled} />
    </label>
  );
}

/** Un número que se guarda al salir del campo o con Intro. */
export function NumField({ label, value, min, max, step, disabled, onSet }: {
  label: string; value: number; min: number; max: number; step: number; disabled: boolean; onSet: (v: number) => void;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  const done = () => {
    if (draft === null) return;
    const v = Number(draft.replace(',', '.'));
    setDraft(null);
    if (Number.isFinite(v) && v !== value) onSet(Math.max(min, Math.min(max, v)));
  };
  return (
    <label className="rc-form__field rc-draw-format__num">
      <span>{label}</span>
      <input className="rc-input" type="number" inputMode="decimal" min={min} max={max} step={step} disabled={disabled}
        value={draft ?? String(Math.round(value * 100) / 100)} onChange={(e) => setDraft(e.target.value)} onBlur={done}
        onKeyDown={(e) => { if (e.key === 'Enter') done(); }} />
    </label>
  );
}

export function TextField({ label, value, disabled, multiline, max, hint, id, onSet }: {
  label: string; value: string; disabled: boolean; multiline?: boolean; max: number; hint?: string; id: string; onSet: (v: string) => void;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  const done = () => {
    if (draft === null) return;
    setDraft(null);
    if (draft !== value) onSet(draft.slice(0, max));
  };
  const common = {
    id, className: 'rc-input', disabled, maxLength: max, value: draft ?? value, onBlur: done,
    'aria-describedby': hint ? `${id}-hint` : undefined,
  };
  return (
    <div className="rc-form__field">
      <label htmlFor={id}>{label}</label>
      {multiline
        ? <textarea {...common} rows={3} onChange={(e) => setDraft(e.target.value)} />
        : <input {...common} type="text" onChange={(e) => setDraft(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') done(); }} />}
      {hint && <small id={`${id}-hint`} className="rc-form__hint">{hint}</small>}
    </div>
  );
}

/** Un número que puede quedar vacío (automático, como el mínimo de un eje). */
export function OptNumField({ label, value, min, max, disabled, hint, id, onSet }: {
  label: string; value: number | null; min?: number; max?: number; disabled: boolean; hint?: string; id: string; onSet: (v: number | null) => void;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  const done = () => {
    if (draft === null) return;
    setDraft(null);
    const raw = draft.trim().replace(',', '.');
    if (!raw) {
      if (value !== null) onSet(null);
      return;
    }
    const v = Number(raw);
    if (!Number.isFinite(v)) return;
    const clamped = Math.max(min ?? -Infinity, Math.min(max ?? Infinity, v));
    if (clamped !== value) onSet(clamped);
  };
  return (
    <div className="rc-form__field rc-draw-format__num">
      <label htmlFor={id}>{label}</label>
      <input id={id} className="rc-input" type="text" inputMode="decimal" disabled={disabled} value={draft ?? (value === null ? '' : String(value))}
        aria-describedby={hint ? `${id}-hint` : undefined} onChange={(e) => setDraft(e.target.value)} onBlur={done}
        onKeyDown={(e) => { if (e.key === 'Enter') done(); }} />
      {hint && <small id={`${id}-hint`} className="rc-form__hint">{hint}</small>}
    </div>
  );
}
