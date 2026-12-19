import { useId, useState, type DragEvent } from 'react';
import { ArrowDown, ArrowUp, Settings2, X } from 'lucide-react';
import { usePreferences } from '../../app/preferences';
import { interpolate } from '../../lib/format';
import {
  addField, addTo, AREAS, isUsed, kindOf, moveField, removeField, removeSlot, shiftField, VALUES, valueCaption, type Area, type Pivot, type Slot,
} from './model/pivots';

/**
 * «Campos de tabla dinámica», como el panel de Excel: arriba, los campos del origen (marcar uno lo agrega: los números a
 * Valores y lo demás a Filas); abajo, las cuatro áreas (Filtros, Columnas, Filas y Valores) con cada campo y sus
 * botones para subirlo, bajarlo, moverlo a otra área, configurarlo o quitarlo. En la computadora también se pueden
 * arrastrar. Es un panel que no bloquea la hoja: cada cambio vuelve a calcular la tabla dinámica (y se puede deshacer).
 */
export function PivotPane({ pivot, readOnly, busy, change, onValueSettings, onFieldSettings, onClose }: {
  pivot: Pivot;
  readOnly: boolean;
  busy: boolean;
  change: (next: Pivot) => void;
  onValueSettings: (index: number) => void;
  onFieldSettings: (field: string) => void;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.pivots;
  const uid = useId();
  const [query, setQuery] = useState('');
  const [drag, setDrag] = useState<{ from: Slot | null; field: string } | null>(null);
  // Mientras se calcula un cambio, los demás esperan (se calcularían sobre la tabla dinámica anterior). Los controles
  // no se desactivan por eso: quien usa el teclado no pierde el foco.
  const off = readOnly;
  const q = query.trim().toLocaleLowerCase();
  const fields = pivot.heads.filter((h) => !q || h.toLocaleLowerCase().includes(q));
  const apply = (next: Pivot) => {
    if (next !== pivot && !busy && !readOnly) change(next);
  };
  const nameOf = (area: Area, index: number) =>
    area === 'values' ? valueCaption(pivot.values[index]!, s.fnPrefix) : pivot[area][index] === VALUES ? s.valuesField : pivot[area][index]!;
  const itemsOf = (area: Area): number => (area === 'values' ? pivot.values.length : pivot[area].length);

  const drop = (e: DragEvent, area: Area, index?: number) => {
    e.preventDefault();
    e.stopPropagation();
    const d = drag;
    setDrag(null);
    if (!d || off) return;
    apply(d.from ? moveField(pivot, d.from, area, index) : addTo(pivot, d.field, area, index));
  };

  return (
    <section className="rc-sheet-find rc-sheet-pivot rc-glass rc-glass--strong" role="dialog" aria-modal="false" aria-labelledby={`${uid}-title`} aria-busy={busy}
      onKeyDown={(e) => { if (e.key === 'Escape') { e.stopPropagation(); onClose(); } }}>
      <div className="rc-sheet-find__head">
        <h2 id={`${uid}-title`} className="rc-card__title">{s.fieldList}</h2>
        <button type="button" className="rc-sheet-tool" aria-label={t.sheets.close} onClick={onClose}><X size={16} /></button>
      </div>
      <p className="rc-sheet-find__status">{readOnly ? s.readOnly : pivot.name}</p>
      <fieldset className="rc-sheet-pivot__fields">
        <legend className="rc-field__label">{s.fieldListHint}</legend>
        <input type="search" className="rc-input" aria-label={s.search} placeholder={s.search} value={query} onChange={(e) => setQuery(e.target.value)} />
        <ul className="rc-sheet-pivot__list">
          {fields.map((h) => {
            const on = isUsed(pivot, h);
            return (
              <li key={h} draggable={!off} onDragStart={(e) => { e.dataTransfer.effectAllowed = 'move'; setDrag({ from: null, field: h }); }} onDragEnd={() => setDrag(null)}>
                <label className="rc-sheet-check">
                  <input type="checkbox" className="rc-check" checked={on} disabled={off} onChange={() => apply(on ? removeField(pivot, h) : addField(pivot, h))} />
                  <span className="rc-sheet-pivot__name">{h}</span>
                  <span className="rc-sheet-pivot__kind">{s.kinds[(kindOf(pivot, h) as 'n' | 'd' | 't')] ?? ''}</span>
                </label>
              </li>
            );
          })}
        </ul>
        {!fields.length && <p className="rc-field__hint">{s.noFields}</p>}
      </fieldset>
      <p className="rc-field__label rc-sheet-pivot__hint">{s.areasHint}</p>
      <div className="rc-sheet-pivot__areas">
        {AREAS.map((area) => {
          const n = itemsOf(area);
          return (
            <section key={area} className={`rc-sheet-pivot__area${drag ? ' is-target' : ''}`} aria-labelledby={`${uid}-${area}`}
              onDragOver={(e) => { if (drag && !off) { e.preventDefault(); e.dataTransfer.dropEffect = 'move'; } }} onDrop={(e) => drop(e, area)}>
              <h3 id={`${uid}-${area}`} className="rc-sheet-pivot__area-title">{s.areas[area]}</h3>
              {n === 0 && <p className="rc-sheet-pivot__empty">{s.emptyArea}</p>}
              <ul className="rc-sheet-pivot__slots">
                {Array.from({ length: n }, (_, index) => {
                  const name = nameOf(area, index);
                  const slot: Slot = { area, index };
                  const isValues = area !== 'values' && pivot[area][index] === VALUES;
                  const targets = AREAS.filter((a) => a !== area && !(isValues && (a === 'values' || a === 'filters')));
                  return (
                    <li key={`${area}${index}`} className="rc-sheet-pivot__slot" draggable={!off}
                      onDragStart={(e) => { e.dataTransfer.effectAllowed = 'move'; setDrag({ from: slot, field: name }); }} onDragEnd={() => setDrag(null)}
                      onDragOver={(e) => { if (drag && !off) { e.preventDefault(); e.stopPropagation(); } }} onDrop={(e) => drop(e, area, index)}>
                      <span className="rc-sheet-pivot__name" title={name}>{name}</span>
                      <span className="rc-sheet-pivot__tools">
                        <button type="button" className="rc-sheet-tool" disabled={off || index === 0} aria-label={interpolate(s.moveUp, { name })} title={interpolate(s.moveUp, { name })}
                          onClick={() => apply(shiftField(pivot, slot, -1))}><ArrowUp size={14} aria-hidden="true" /></button>
                        <button type="button" className="rc-sheet-tool" disabled={off || index === n - 1} aria-label={interpolate(s.moveDown, { name })}
                          title={interpolate(s.moveDown, { name })} onClick={() => apply(shiftField(pivot, slot, 1))}><ArrowDown size={14} aria-hidden="true" /></button>
                        <select className="rc-sheet-pivot__move" value="" disabled={off} aria-label={interpolate(s.moveTo, { name })} title={interpolate(s.moveTo, { name })}
                          onChange={(e) => { if (e.target.value) apply(moveField(pivot, slot, e.target.value as Area)); }}>
                          <option value="">⇄</option>
                          {targets.map((a) => <option key={a} value={a}>{s.areas[a]}</option>)}
                        </select>
                        {!isValues && (
                          <button type="button" className="rc-sheet-tool" disabled={readOnly} aria-label={interpolate(s.settingsOf, { name })} title={interpolate(s.settingsOf, { name })}
                            onClick={() => (area === 'values' ? onValueSettings(index) : onFieldSettings(pivot[area][index]!))}><Settings2 size={14} aria-hidden="true" /></button>
                        )}
                        {!isValues && (
                          <button type="button" className="rc-sheet-tool" disabled={off} aria-label={interpolate(s.remove, { name })} title={interpolate(s.remove, { name })}
                            onClick={() => apply(removeSlot(pivot, slot))}><X size={14} aria-hidden="true" /></button>
                        )}
                      </span>
                    </li>
                  );
                })}
              </ul>
            </section>
          );
        })}
      </div>
    </section>
  );
}
