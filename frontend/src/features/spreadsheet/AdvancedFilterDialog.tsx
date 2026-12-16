import { useId, useState, type FormEvent } from 'react';
import { usePreferences } from '../../app/preferences';
import { Modal } from './Chrome';
import { ApiError } from '../../lib/api';
import { checkAdvanced, parseSheetRange, type AdvancedAction, type AdvancedRequest } from './model/filter';
import type { SheetMeta } from './model/types';

type Props = {
  sheets: readonly SheetMeta[];
  /** La hoja activa: la del filtro en el lugar o la del destino al copiar (como en Excel). */
  current: string;
  initial: { list: string; criteria: string; unique: boolean };
  describeError: (e: unknown) => string;
  save: (q: AdvancedRequest) => Promise<void>;
  onClose: () => void;
};

/**
 * Datos → Filtro avanzado, como el cuadro de Excel: filtrar la lista en el mismo lugar o copiar a otro lugar, con el
 * rango de la lista, el de criterios (puede estar en otra hoja), el destino y «Solo registros únicos». Si copiar
 * reemplazaría datos, pide confirmarlo (se puede deshacer).
 */
export default function AdvancedFilterDialog({ sheets, current, initial, describeError, save, onClose }: Props) {
  const { t } = usePreferences();
  const s = t.sheets.advanced;
  const ids = { list: useId(), criteria: useId(), copyTo: useId(), hint: useId(), copyHint: useId(), error: useId() };
  const [action, setAction] = useState<AdvancedAction>('filter');
  const [list, setList] = useState(initial.list);
  const [criteria, setCriteria] = useState(initial.criteria);
  const [copyTo, setCopyTo] = useState('');
  const [unique, setUnique] = useState(initial.unique);
  const [error, setError] = useState<{ field: 'list' | 'criteria' | 'copyTo' | null; text: string } | null>(null);
  const [replace, setReplace] = useState(false);
  const [busy, setBusy] = useState(false);

  const edited = () => {
    setError(null);
    setReplace(false);
  };
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const parsedList = parseSheetRange(list, sheets, current);
    const parsedCriteria = criteria.trim() ? parseSheetRange(criteria, sheets, current) : null;
    const parsedCopy = action === 'copy' ? parseSheetRange(copyTo, sheets, current) : null;
    const problem = checkAdvanced({ action, list: parsedList, criteriaText: criteria, criteria: parsedCriteria, copyTo: parsedCopy }, current);
    if (problem || !parsedList) {
      const field = problem === 'criteria' ? 'criteria' : problem === 'copyTo' || problem === 'copySheet' ? 'copyTo' : 'list';
      return setError({ field, text: s.errors[problem ?? 'list'] });
    }
    setBusy(true);
    setError(null);
    try {
      await save({ sheet: current, action, list: parsedList, criteria: parsedCriteria, copyTo: parsedCopy?.rect ?? null, unique, overwrite: replace });
      onClose();
    } catch (err) {
      setBusy(false);
      if (err instanceof ApiError && err.code === 'sheet.extract_not_empty') {
        setReplace(true);
        return setError({ field: null, text: s.replaceAsk });
      }
      const code = err instanceof ApiError ? err.code : '';
      const field = code.startsWith('sheet.criteria') ? 'criteria' : code.startsWith('sheet.extract') ? 'copyTo' : code ? 'list' : null;
      setError({ field, text: describeError(err) });
    }
  };
  const describedBy = (field: 'list' | 'criteria' | 'copyTo', extra?: string) =>
    [extra ?? '', error?.field === field ? ids.error : ''].filter(Boolean).join(' ') || undefined;
  const field = (key: 'list' | 'criteria' | 'copyTo', label: string, value: string, set: (v: string) => void, disabled = false, extra?: string) => (
    <label className="rc-field" htmlFor={ids[key]}>
      <span className="rc-field__label">{label}</span>
      <input id={ids[key]} className="rc-input" value={value} spellCheck={false} autoComplete="off" disabled={disabled}
        aria-invalid={error?.field === key || undefined} aria-describedby={describedBy(key, extra)}
        onChange={(e) => { set(e.target.value); edited(); }} onFocus={(e) => e.currentTarget.select()} />
    </label>
  );
  return (
    <Modal title={s.title} onClose={onClose}>
      <form className="rc-form" noValidate onSubmit={(e) => void submit(e)}>
        <fieldset className="rc-sheet-fieldset">
          <legend className="rc-field__label">{s.action}</legend>
          {(['filter', 'copy'] as const).map((a) => (
            <label key={a} className="rc-sheet-check">
              <input type="radio" name="rc-advanced-action" value={a} checked={action === a} onChange={() => { setAction(a); edited(); }} />
              {a === 'filter' ? s.inPlace : s.copy}
            </label>
          ))}
        </fieldset>
        {field('list', s.list, list, setList)}
        {field('criteria', s.criteria, criteria, setCriteria, false, ids.hint)}
        <p id={ids.hint} className="rc-field__hint">{s.hint}</p>
        {field('copyTo', s.copyTo, copyTo, setCopyTo, action !== 'copy', action === 'copy' ? ids.copyHint : undefined)}
        {action === 'copy' && <p id={ids.copyHint} className="rc-field__hint">{s.copyHint}</p>}
        <label className="rc-sheet-check">
          <input type="checkbox" checked={unique} onChange={(e) => { setUnique(e.target.checked); edited(); }} />
          {s.unique}
        </label>
        {error && <p id={ids.error} className="rc-form__error" role="alert">{error.text}</p>}
        <div className="rc-row">
          <button type="submit" className={`rc-btn ${replace ? 'rc-btn--danger' : 'rc-btn--primary'} rc-btn--sm`} disabled={busy}>
            {replace ? s.replace : s.ok}
          </button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{t.sheets.cancel}</button>
        </div>
      </form>
    </Modal>
  );
}
