import { useId, useState } from 'react';
import { usePreferences } from '../../app/preferences';
import { Modal } from './Chrome';
import { canSearch, DEFAULT_SPECIAL, SPECIAL_COLUMNS, VALUE_TYPES, type SpecialChoice, type SpecialKind, type ValueType } from './model/special';

/** Inicio → Buscar y seleccionar → Ir a especial, como el cuadro de Excel: qué celdas elegir (constantes, fórmulas,
 * celdas en blanco, región actual, objetos, diferencias, precedentes y dependientes, última celda, solo visibles,
 * formatos condicionales o validación). `run` busca y elige; si no hay nada, devuelve el aviso y el cuadro sigue abierto. */
export function GoToSpecialDialog({ initial, run, onClose }: {
  initial?: SpecialChoice;
  run: (choice: SpecialChoice) => Promise<string | null>;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.special;
  const name = useId();
  const errorId = useId();
  const [choice, setChoice] = useState<SpecialChoice>(initial ?? DEFAULT_SPECIAL);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (patch: Partial<SpecialChoice>) => {
    setChoice((c) => ({ ...c, ...patch }));
    setError(null);
  };
  const withTypes = choice.kind === 'constants' || choice.kind === 'formulas';
  const withLevels = choice.kind === 'precedents' || choice.kind === 'dependents';
  const withSame = choice.kind === 'cond_formats' || choice.kind === 'validation';
  const toggleType = (v: ValueType) => set({ types: choice.types.includes(v) ? choice.types.filter((x) => x !== v) : [...choice.types, v] });

  const submit = async () => {
    if (busy || !canSearch(choice)) return;
    setBusy(true);
    try {
      const problem = await run(choice);
      if (problem) setError(problem);
    } finally {
      setBusy(false);
    }
  };

  // Las opciones que acompañan a una elección van justo debajo de ella (como en Excel, sangradas).
  const sub = (kind: SpecialKind) => {
    if (kind === 'formulas' && withTypes) {
      return (
        <fieldset className="rc-sheet-special__sub">
          <legend className="sr-only">{s.typesLegend}</legend>
          {VALUE_TYPES.map((v) => (
            <label key={v} className="rc-sheet-check">
              <input type="checkbox" checked={choice.types.includes(v)} onChange={() => toggleType(v)} />
              {s.types[v]}
            </label>
          ))}
        </fieldset>
      );
    }
    if (kind === 'dependents' && withLevels) {
      return (
        <fieldset className="rc-sheet-special__sub">
          <legend className="sr-only">{s.levelsLegend}</legend>
          {(['direct', 'all'] as const).map((v) => (
            <label key={v} className="rc-sheet-check">
              <input type="radio" name={`${name}-levels`} checked={choice.levels === v} onChange={() => set({ levels: v })} />
              {s.levels[v]}
            </label>
          ))}
        </fieldset>
      );
    }
    if (kind === 'validation' && withSame) {
      return (
        <fieldset className="rc-sheet-special__sub">
          <legend className="sr-only">{s.sameLegend}</legend>
          {([false, true] as const).map((v) => (
            <label key={String(v)} className="rc-sheet-check">
              <input type="radio" name={`${name}-same`} checked={choice.same === v} onChange={() => set({ same: v })} />
              {v ? s.same : s.all}
            </label>
          ))}
        </fieldset>
      );
    }
    return null;
  };

  return (
    <Modal title={s.title} onClose={onClose}>
      <form className="rc-form" onSubmit={(e) => { e.preventDefault(); void submit(); }}>
        <fieldset className="rc-sheet-special" aria-describedby={error ? errorId : undefined}>
          <legend className="rc-sheet-special__legend">{s.choose}</legend>
          {SPECIAL_COLUMNS.map((col, i) => (
            <div key={i} className="rc-sheet-special__col">
              {col.map((kind) => (
                <div key={kind}>
                  <label className="rc-sheet-check">
                    <input type="radio" name={name} checked={choice.kind === kind} onChange={() => set({ kind })} />
                    {s.kinds[kind]}
                  </label>
                  {sub(kind)}
                </div>
              ))}
            </div>
          ))}
        </fieldset>
        {error && <p id={errorId} className="rc-form__error" role="alert">{error}</p>}
        <div className="rc-row">
          <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm" disabled={busy || !canSearch(choice)}>{s.ok}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{t.sheets.cancel}</button>
        </div>
      </form>
    </Modal>
  );
}
