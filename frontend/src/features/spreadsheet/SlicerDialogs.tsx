/**
 * Los cuadros de diálogo de las segmentaciones de datos: «Insertar segmentación de datos» (un campo por casilla, una
 * segmentación por campo, como Excel), «Configuración de segmentación de datos» (nombre, título, encabezado, orden,
 * columnas de botones y estilo) y la lista de elementos con casillas (para elegir con el teclado o un lector de
 * pantalla, porque los botones de la hoja se usan con el ratón o el dedo).
 */
import { useId, useState, type FormEvent } from 'react';
import { usePreferences } from '../../app/preferences';
import { interpolate } from '../../lib/format';
import { Modal } from './Chrome';
import type { SlicerDrawing } from './model/drawings';
import { MAX_COLS, SLICER_STYLES, slicerColors, type SlicerData, type SlicerFields, type SlicerStyle } from './model/slicers';

/** Insertar → Segmentación de datos: los campos de la tabla dinámica o de la tabla, con una casilla cada uno. */
export function SlicerInsertDialog({ fields, save, onClose }: {
  fields: string[];
  save: (chosen: string[]) => Promise<void>;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.slicers;
  const uid = useId();
  const [chosen, setChosen] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const toggle = (f: string, on: boolean) => {
    setError(null);
    setChosen((list) => (on ? fields.filter((x) => x === f || list.includes(x)) : list.filter((x) => x !== f)));
  };
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!chosen.length) return setError(s.needField);
    setBusy(true);
    try {
      await save(chosen);
      onClose();
    } catch {
      setBusy(false);
    }
  };
  return (
    <Modal title={s.insertTitle} onClose={onClose}>
      <form className="rc-form" noValidate onSubmit={(e) => void submit(e)}>
        <fieldset className="rc-slicer-dialog__list" aria-describedby={error ? `${uid}-error` : undefined}>
          <legend className="rc-field__label">{s.insertHint}</legend>
          {fields.map((f) => (
            <label key={f} className="rc-sheet-check">
              <input type="checkbox" checked={chosen.includes(f)} onChange={(e) => toggle(f, e.target.checked)} />
              {f}
            </label>
          ))}
        </fieldset>
        {error && <p id={`${uid}-error`} className="rc-form__error" role="alert">{error}</p>}
        <div className="rc-row">
          <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm" disabled={busy}>{s.ok}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{t.sheets.cancel}</button>
        </div>
      </form>
    </Modal>
  );
}

/** El nombre de un estilo como lo lee un lector de pantalla («Estilo de segmentación claro 1»). */
export function styleLabel(style: SlicerStyle, text: { styleLight: string; styleDark: string }): string {
  const i = SLICER_STYLES.indexOf(style);
  return interpolate(i < 6 ? text.styleLight : text.styleDark, { n: (i % 6) + 1 });
}

type SettingsPatch = Partial<Pick<SlicerFields, 'caption' | 'header' | 'sort' | 'cols' | 'style'>> & { name?: string };

/** Configuración de segmentación de datos (y su estilo, que en Excel está en la misma pestaña). */
export function SlicerSettingsDialog({ slicer: o, source, save, describeError, onClose }: {
  slicer: SlicerDrawing;
  /** «Origen: tabla dinámica TablaDinámica1 · campo Región». */
  source: string;
  save: (patch: SettingsPatch) => Promise<void>;
  describeError: (e: unknown) => string;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.slicers;
  const uid = useId();
  const [name, setName] = useState(o.name);
  const [caption, setCaption] = useState(o.caption);
  const [header, setHeader] = useState(o.header);
  const [sort, setSort] = useState(o.sort);
  const [cols, setCols] = useState(String(o.cols));
  const [style, setStyle] = useState<SlicerStyle>(o.style);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const n = Number(cols);
    if (!name.trim()) return setError(s.needName);
    if (!Number.isInteger(n) || n < 1 || n > MAX_COLS) return setError(interpolate(s.badCols, { n: MAX_COLS }));
    setBusy(true);
    setError(null);
    try {
      await save({ name: name.trim(), caption: caption.trim(), header, sort, cols: n, style });
      onClose();
    } catch (err) {
      setError(describeError(err));
      setBusy(false);
    }
  };
  return (
    <Modal title={s.settingsTitle} onClose={onClose}>
      <form className="rc-form" noValidate onSubmit={(e) => void submit(e)}>
        <p className="rc-field__hint">{source}</p>
        <label className="rc-field" htmlFor={`${uid}-name`}>
          <span className="rc-field__label">{s.name}</span>
          <input id={`${uid}-name`} className="rc-input" value={name} maxLength={255} autoComplete="off" onChange={(e) => { setName(e.target.value); setError(null); }} />
        </label>
        <label className="rc-field" htmlFor={`${uid}-caption`}>
          <span className="rc-field__label">{s.caption}</span>
          <input id={`${uid}-caption`} className="rc-input" value={caption} maxLength={255} autoComplete="off" placeholder={o.field}
            aria-describedby={`${uid}-caption-hint`} onChange={(e) => setCaption(e.target.value)} />
        </label>
        <p id={`${uid}-caption-hint`} className="rc-field__hint">{s.captionHint}</p>
        <label className="rc-sheet-check">
          <input type="checkbox" checked={header} onChange={(e) => setHeader(e.target.checked)} />
          {s.header}
        </label>
        <fieldset className="rc-slicer-dialog__group">
          <legend className="rc-field__label">{s.sort}</legend>
          <label className="rc-sheet-check">
            <input type="radio" name={`${uid}-sort`} checked={sort === 'asc'} onChange={() => setSort('asc')} />
            {s.sortAsc}
          </label>
          <label className="rc-sheet-check">
            <input type="radio" name={`${uid}-sort`} checked={sort === 'desc'} onChange={() => setSort('desc')} />
            {s.sortDesc}
          </label>
        </fieldset>
        <label className="rc-field" htmlFor={`${uid}-cols`}>
          <span className="rc-field__label">{s.cols}</span>
          <input id={`${uid}-cols`} className="rc-input" type="number" inputMode="numeric" min={1} max={MAX_COLS} step={1} value={cols}
            onChange={(e) => { setCols(e.target.value); setError(null); }} />
        </label>
        <fieldset className="rc-slicer-dialog__group">
          <legend className="rc-field__label">{s.style}</legend>
          <div className="rc-slicer-styles">
            {SLICER_STYLES.map((st) => {
              const c = slicerColors(st);
              const label = styleLabel(st, s);
              return (
                <label key={st} className={`rc-slicer-swatch${style === st ? ' is-on' : ''}`} title={label}>
                  <input type="radio" className="sr-only" name={`${uid}-style`} checked={style === st} aria-label={label} onChange={() => setStyle(st)} />
                  <span aria-hidden="true" className="rc-slicer-swatch__box" style={{ borderColor: c.border }}>
                    <span style={{ background: c.on.bg, borderColor: c.on.border }} />
                    <span style={{ background: c.off.bg, borderColor: c.off.border }} />
                  </span>
                </label>
              );
            })}
          </div>
        </fieldset>
        {error && <p className="rc-form__error" role="alert">{error}</p>}
        <div className="rc-row">
          <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm" disabled={busy}>{s.ok}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{t.sheets.cancel}</button>
        </div>
      </form>
    </Modal>
  );
}

/**
 * Los elementos de una segmentación con casillas: los marcados son los que se muestran. Aceptar elige esos (todos =
 * sin filtro). Los que no tienen datos con los demás filtros lo dicen en su nombre.
 */
export function SlicerItemsDialog({ slicer: o, data, save, onClose }: {
  slicer: SlicerDrawing;
  data: SlicerData | undefined;
  /** Las claves elegidas, o null si quedan todas. */
  save: (keys: string[] | null) => void;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.slicers;
  const uid = useId();
  const items = data?.items ?? [];
  const [on, setOn] = useState<Set<string>>(() => new Set(items.filter((x) => x.selected).map((x) => x.key)));
  const [error, setError] = useState<string | null>(null);
  const all = items.length > 0 && items.every((x) => on.has(x.key));
  const note = !data ? s.failed : data.missing === 'target' ? s.missingTarget : data.missing === 'field' ? s.missingField
    : data.error ? s.failed : !items.length ? s.empty : '';
  const set = (key: string, checked: boolean) => {
    setError(null);
    setOn((prev) => {
      const next = new Set(prev);
      if (checked) next.add(key);
      else next.delete(key);
      return next;
    });
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (note) return onClose();
    if (!on.size) return setError(s.needOne);
    const keys = items.filter((x) => on.has(x.key)).map((x) => x.key);
    const before = items.filter((x) => x.selected).map((x) => x.key);
    onClose();
    if (keys.length === before.length && keys.every((k) => before.includes(k))) return;
    save(keys.length >= items.length ? null : keys);
  };
  return (
    <Modal title={interpolate(s.itemsTitle, { name: o.caption || o.field })} onClose={onClose}>
      <form className="rc-form" noValidate onSubmit={submit}>
        {note ? <p className="rc-field__hint">{note}</p> : (
          <fieldset className="rc-slicer-dialog__list" aria-describedby={`${uid}-hint`}>
            <legend id={`${uid}-hint`} className="rc-field__label">{s.itemsHint}</legend>
            <label className="rc-sheet-check">
              <input type="checkbox" checked={all} onChange={(e) => {
                setError(null);
                setOn(e.target.checked ? new Set(items.map((x) => x.key)) : new Set());
              }} />
              {s.selectAll}
            </label>
            {items.map((x) => (
              <label key={x.key} className={`rc-sheet-check${x.data ? '' : ' is-empty'}`}>
                <input type="checkbox" checked={on.has(x.key)} onChange={(e) => set(x.key, e.target.checked)} />
                {x.data ? x.label : interpolate(s.noData, { label: x.label })}
              </label>
            ))}
          </fieldset>
        )}
        {data?.truncated && <p className="rc-field__hint">{s.truncated}</p>}
        {error && <p className="rc-form__error" role="alert">{error}</p>}
        <div className="rc-row">
          <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm">{s.ok}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{t.sheets.cancel}</button>
        </div>
      </form>
    </Modal>
  );
}
