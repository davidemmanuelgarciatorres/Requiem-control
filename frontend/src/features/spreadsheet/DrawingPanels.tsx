/**
 * Los cuadros de los objetos de dibujo: la galería de Insertar → Formas, la de Insertar → Íconos (con búsqueda), el
 * panel «Formato» del objeto elegido (relleno, contorno, texto, tamaño, giro, nombre y texto alternativo, organizar) y
 * el Panel de selección (todos los objetos de la hoja, para elegirlos, ocultarlos, cambiarles el nombre u ordenarlos).
 */
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { ArrowDown, ArrowUp, Eye, EyeOff, FlipHorizontal2, FlipVertical2, X } from 'lucide-react';
import { usePreferences } from '../../app/preferences';
import { interpolate } from '../../lib/format';
import { Modal } from './Chrome';
import { Content } from './DrawingLayer';
import { ICONS, ICON_NAMES } from './model/icons';
import { LINES, MAX_PX, SHAPE_GROUPS, shapePath, type AlignMode, type Drawing, type OrderMode, type ShapeName } from './model/drawings';
import type { Drawings } from './useDrawings';

type Dict = ReturnType<typeof usePreferences>['t']['sheets']['drawings'];

/** Insertar → Formas: al elegir una, se dibuja arrastrando en la hoja. */
export function ShapeGallery({ onPick, onClose }: { onPick: (shape: ShapeName) => void; onClose: () => void }) {
  const { t } = usePreferences();
  const d = t.sheets.drawings;
  return (
    <Modal title={d.shapesTitle} onClose={onClose} wide>
      <div className="rc-draw-gallery">
        {SHAPE_GROUPS.map((g) => (
          <section key={g.id} className="rc-draw-gallery__group" aria-labelledby={`rc-shapes-${g.id}`}>
            <h3 id={`rc-shapes-${g.id}`} className="rc-draw-gallery__title">{d.groups[g.id]}</h3>
            <div className="rc-draw-gallery__grid">
              {g.shapes.map((shape) => {
                const { d: path, extra } = shapePath(shape, 28, LINES.has(shape) ? 28 : 22);
                return (
                  <button key={shape} type="button" className="rc-draw-gallery__item" aria-label={d.shapes[shape]} title={d.shapes[shape]} onClick={() => onPick(shape)}>
                    <svg width="28" height="28" viewBox="-1 -4 30 32" aria-hidden="true">
                      <path d={path} fill={LINES.has(shape) ? 'none' : 'currentColor'} fillOpacity={0.18} stroke="currentColor" strokeWidth={1.5} />
                      {extra && <path d={extra} fill="none" stroke="currentColor" strokeWidth={1.5} />}
                    </svg>
                  </button>
                );
              })}
            </div>
          </section>
        ))}
      </div>
    </Modal>
  );
}

/** Insertar → Íconos: la biblioteca de íconos de la hoja, con búsqueda por nombre (en español o en inglés). */
export function IconGallery({ onPick, onClose }: { onPick: (icon: string, svg: SVGSVGElement | null) => void; onClose: () => void }) {
  const { t } = usePreferences();
  const d = t.sheets.drawings;
  const [q, setQ] = useState('');
  const names = d.icons as Record<string, string>;
  const fold = (v: string) => v.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  const shown = useMemo(() => {
    const k = fold(q.trim());
    return ICON_NAMES.filter((n) => !k || fold(names[n] ?? '').includes(k) || n.includes(k));
  }, [q, names]);
  return (
    <Modal title={d.iconsTitle} onClose={onClose} wide>
      <label className="rc-form__field">
        <span>{d.search}</span>
        <input className="rc-input" type="search" value={q} onChange={(e) => setQ(e.target.value)} />
      </label>
      {shown.length === 0 && <p className="rc-sheet-find__status">{d.noIcons}</p>}
      <div className="rc-draw-gallery__grid rc-draw-gallery__grid--icons">
        {shown.map((n) => {
          const Icon = ICONS[n]!;
          return (
            <button key={n} type="button" className="rc-draw-gallery__item" aria-label={names[n] ?? n} title={names[n] ?? n}
              onClick={(e) => onPick(n, e.currentTarget.querySelector('svg'))}>
              <Icon size={24} aria-hidden="true" />
            </button>
          );
        })}
      </div>
    </Modal>
  );
}

/** Un campo de color que guarda al cerrar el selector (no con cada paso del arrastre). */
function ColorField({ label, value, disabled, onPick }: { label: string; value: string; disabled: boolean; onPick: (c: string) => void }) {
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
function NumField({ label, value, min, max, step, disabled, onSet }: {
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

function TextField({ label, value, disabled, multiline, max, hint, id, onSet }: {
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

const ALIGNS: AlignMode[] = ['left', 'center', 'right', 'top', 'middle', 'bottom', 'distributeH', 'distributeV'];
const ORDERS: OrderMode[] = ['front', 'forward', 'backward', 'back'];

/** Formato del objeto (o de los objetos) elegidos. Cada cambio es una operación con deshacer. */
export function FormatPanel({ dw, focus, onClose }: { dw: Drawings; focus?: 'arrange' | 'alt'; onClose: () => void }) {
  const { t } = usePreferences();
  const d = t.sheets.drawings;
  const f = d.format;
  const objs = dw.chosen;
  const ro = dw.ctl.readOnly;
  const one = objs.length === 1 ? objs[0]! : null;
  const box = useRef<HTMLElement>(null);
  const iconRef = useRef<HTMLSpanElement>(null);
  const [lock, setLock] = useState(true);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const target = focus === 'alt' ? el.querySelector<HTMLElement>('#rc-draw-alt') : focus === 'arrange' ? el.querySelector<HTMLElement>('#rc-draw-arrange button') : null;
    (target ?? el.querySelector<HTMLElement>('input, button'))?.focus();
  }, [focus]);

  const apply = (fn: (o: Drawing) => Drawing | null) => {
    const out = objs.map(fn).filter((o): o is Drawing => !!o);
    if (out.length) dw.ctl.commit(out);
  };
  const shapes = objs.filter((o): o is Extract<Drawing, { kind: 'shape' | 'text' }> => o.kind === 'shape' || o.kind === 'text');
  const filled = shapes.filter((o) => !LINES.has(o.shape));
  const lined = objs.filter((o) => o.kind !== 'icon');
  const icons = objs.filter((o) => o.kind === 'icon');
  const firstShape = shapes[0];
  const firstFilled = filled[0];
  const firstLined = lined[0] as Extract<Drawing, { kind: 'shape' | 'text' | 'image' }> | undefined;
  const font = firstFilled?.font;
  const setFont = (patch: Partial<NonNullable<typeof font>>) =>
    apply((o) => ((o.kind === 'shape' || o.kind === 'text') && !LINES.has(o.shape) ? { ...o, font: { ...o.font, ...patch } } : null));

  let body: ReactNode;
  if (!objs.length) body = <p className="rc-sheet-find__status">{d.noSelection}</p>;
  else {
    body = (
      <>
        {objs.length > 1 && <p className="rc-sheet-find__status">{interpolate(f.several, { n: objs.length })}</p>}
        {one && (
          <div className="rc-draw-format__preview" aria-hidden="true">
            <div className="rc-draw-format__thumb">
              <Content o={{ ...one, rot: 0 }} w={64} h={Math.max(8, Math.min(64, (64 * one.h) / Math.max(one.w, 1)))} zoom={0.5} url={dw.ctl.imageUrl} />
            </div>
          </div>
        )}
        {(filled.length > 0 || lined.length > 0 || icons.length > 0) && (
          <fieldset className="rc-draw-format__set">
            <legend>{f.colors}</legend>
            {firstFilled && (
              <div className="rc-draw-format__row">
                <ColorField label={f.fill} value={firstFilled.fill ?? '#FFFFFF'} disabled={ro || firstFilled.fill === null}
                  onPick={(c) => apply((o) => ((o.kind === 'shape' || o.kind === 'text') && !LINES.has(o.shape) ? { ...o, fill: c } : null))} />
                <label className="rc-check">
                  <input type="checkbox" checked={firstFilled.fill === null} disabled={ro}
                    onChange={(e) => apply((o) => ((o.kind === 'shape' || o.kind === 'text') && !LINES.has(o.shape) ? { ...o, fill: e.target.checked ? null : '#4472C4' } : null))} />
                  <span>{f.noFill}</span>
                </label>
              </div>
            )}
            {firstLined && (
              <div className="rc-draw-format__row">
                <ColorField label={firstLined.kind === 'image' ? f.border : f.line} value={firstLined.line ?? '#000000'} disabled={ro || firstLined.line === null}
                  onPick={(c) => apply((o) => (o.kind !== 'icon' ? { ...o, line: c } : null))} />
                <label className="rc-check">
                  <input type="checkbox" checked={firstLined.line === null} disabled={ro}
                    onChange={(e) => apply((o) => (o.kind !== 'icon' ? { ...o, line: e.target.checked ? null : '#2F528F' } : null))} />
                  <span>{firstLined.kind === 'image' ? f.noBorder : f.noLine}</span>
                </label>
                <NumField label={f.width} value={firstLined.lw} min={0.25} max={20} step={0.25} disabled={ro || firstLined.line === null}
                  onSet={(v) => apply((o) => (o.kind !== 'icon' ? { ...o, lw: v } : null))} />
              </div>
            )}
            {icons.length > 0 && (
              <div className="rc-draw-format__row">
                <ColorField label={f.iconColor} value={(icons[0] as Extract<Drawing, { kind: 'icon' }>).fill} disabled={ro}
                  onPick={(c) => {
                    for (const o of icons) {
                      const svg = o.kind === 'icon' ? iconRef.current?.querySelector<SVGSVGElement>(`[data-icon="${o.icon}"] svg`) ?? null : null;
                      void dw.recolorIcon(o, c, svg);
                    }
                  }} />
                <span ref={iconRef} hidden>
                  {[...new Set(icons.map((o) => (o.kind === 'icon' ? o.icon : '')))].map((n) => {
                    const Icon = ICONS[n];
                    return Icon ? <span key={n} data-icon={n}><Icon size={24} /></span> : null;
                  })}
                </span>
              </div>
            )}
          </fieldset>
        )}
        {firstFilled && font && (
          <fieldset className="rc-draw-format__set">
            <legend>{f.text}</legend>
            {one && firstFilled === one && (
              <TextField id="rc-draw-text" label={f.text} value={firstFilled.text} disabled={ro} multiline max={5000}
                onSet={(v) => apply((o) => (o.id === one.id && (o.kind === 'shape' || o.kind === 'text') ? { ...o, text: v } : null))} />
            )}
            <div className="rc-draw-format__row">
              <NumField label={f.fontSize} value={font.sz} min={6} max={96} step={1} disabled={ro} onSet={(v) => setFont({ sz: Math.round(v) })} />
              <ColorField label={f.fontColor} value={font.color} disabled={ro} onPick={(c) => setFont({ color: c })} />
            </div>
            <div className="rc-draw-format__row" role="group" aria-label={f.fontStyle}>
              {(['b', 'i', 'u'] as const).map((k) => (
                <button key={k} type="button" className="rc-btn rc-btn--ghost rc-btn--sm" aria-pressed={font[k]} disabled={ro} onClick={() => setFont({ [k]: !font[k] })}>
                  {f[k]}
                </button>
              ))}
            </div>
            <div className="rc-draw-format__row">
              <label className="rc-form__field">
                <span>{f.alignH}</span>
                <select className="rc-input" value={font.align} disabled={ro} onChange={(e) => setFont({ align: e.target.value as typeof font.align })}>
                  {(['left', 'center', 'right'] as const).map((a) => <option key={a} value={a}>{f[a]}</option>)}
                </select>
              </label>
              <label className="rc-form__field">
                <span>{f.alignV}</span>
                <select className="rc-input" value={font.valign} disabled={ro} onChange={(e) => setFont({ valign: e.target.value as typeof font.valign })}>
                  {(['top', 'middle', 'bottom'] as const).map((a) => <option key={a} value={a}>{f[a]}</option>)}
                </select>
              </label>
            </div>
          </fieldset>
        )}
        {one && (
          <fieldset className="rc-draw-format__set">
            <legend>{f.size}</legend>
            <div className="rc-draw-format__row">
              <NumField label={f.w} value={one.w} min={LINES.has(firstShape?.shape ?? '') ? 0.01 : 1} max={MAX_PX} step={1} disabled={ro}
                onSet={(w) => apply((o) => ({ ...o, w, h: lock && one.w > 0 ? Math.max(0.01, Math.min(MAX_PX, Math.round(((o.h * w) / one.w) * 100) / 100)) : o.h }))} />
              <NumField label={f.h} value={one.h} min={LINES.has(firstShape?.shape ?? '') ? 0.01 : 1} max={MAX_PX} step={1} disabled={ro}
                onSet={(h) => apply((o) => ({ ...o, h, w: lock && one.h > 0 ? Math.max(0.01, Math.min(MAX_PX, Math.round(((o.w * h) / one.h) * 100) / 100)) : o.w }))} />
            </div>
            <label className="rc-check">
              <input type="checkbox" checked={lock} onChange={(e) => setLock(e.target.checked)} disabled={ro} />
              <span>{f.lock}</span>
            </label>
            <div className="rc-draw-format__row">
              <NumField label={f.rotation} value={one.rot} min={-360} max={360} step={1} disabled={ro} onSet={(rot) => apply((o) => ({ ...o, rot }))} />
              <button type="button" className="rc-sheet-tool" aria-label={t.sheets.cmd.flipHorizontal} title={t.sheets.cmd.flipHorizontal} aria-pressed={one.fh} disabled={ro}
                onClick={() => dw.transform('flipH')}><FlipHorizontal2 size={16} /></button>
              <button type="button" className="rc-sheet-tool" aria-label={t.sheets.cmd.flipVertical} title={t.sheets.cmd.flipVertical} aria-pressed={one.fv} disabled={ro}
                onClick={() => dw.transform('flipV')}><FlipVertical2 size={16} /></button>
            </div>
          </fieldset>
        )}
        {one && (
          <fieldset className="rc-draw-format__set">
            <legend>{f.identity}</legend>
            <TextField id="rc-draw-name" label={f.name} value={one.name} disabled={ro} max={100}
              onSet={(v) => v.trim() && apply((o) => (o.id === one.id ? { ...o, name: v.trim() } : null))} />
            <TextField id="rc-draw-alt" label={f.alt} value={one.alt} disabled={ro} multiline max={2000} hint={f.altHint}
              onSet={(v) => apply((o) => (o.id === one.id ? { ...o, alt: v } : null))} />
          </fieldset>
        )}
        <fieldset id="rc-draw-arrange" className="rc-draw-format__set">
          <legend>{f.arrange}</legend>
          <div className="rc-draw-format__row rc-draw-format__wrap">
            {ORDERS.map((m) => (
              <button key={m} type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={ro} onClick={() => dw.order(m)}>{d.order[m]}</button>
            ))}
          </div>
          <div className="rc-draw-format__row rc-draw-format__wrap" role="group" aria-label={t.sheets.cmd.alignObjects}>
            {ALIGNS.map((m) => (
              <button key={m} type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={ro || objs.length < (m.startsWith('distribute') ? 3 : 2)}
                onClick={() => dw.align(m)}>{d.align[m]}</button>
            ))}
          </div>
          <div className="rc-draw-format__row">
            <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={ro || objs.length < 2} onClick={dw.group}>{t.sheets.cmd.groupObjects}</button>
            <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={ro || !objs.some((o) => o.group)} onClick={dw.ungroup}>{t.sheets.cmd.ungroupObjects}</button>
          </div>
        </fieldset>
      </>
    );
  }

  return (
    <section ref={box} className="rc-sheet-find rc-draw-panel rc-glass rc-glass--strong" role="dialog" aria-modal="false" aria-labelledby="rc-draw-format-title"
      onKeyDown={(e) => { if (e.key === 'Escape') { e.stopPropagation(); onClose(); } }}>
      <div className="rc-sheet-find__head">
        <h2 id="rc-draw-format-title" className="rc-card__title">{one ? interpolate(f.titleOf, { name: one.name }) : f.title}</h2>
        <button type="button" className="rc-sheet-tool" aria-label={t.sheets.close} onClick={onClose}><X size={16} /></button>
      </div>
      {body}
    </section>
  );
}

/** Diseño de página → Panel de selección: los objetos de la hoja, del de más arriba al de más abajo. */
export function SelectionPane({ dw, onClose }: { dw: Drawings; onClose: () => void }) {
  const { t } = usePreferences();
  const d: Dict = t.sheets.drawings;
  const p = d.pane;
  const ro = dw.ctl.readOnly;
  const list = [...dw.ctl.objects].reverse();
  const [renaming, setRenaming] = useState<{ id: string; value: string } | null>(null);
  const rename = () => {
    const r = renaming;
    setRenaming(null);
    const o = r && dw.ctl.objects.find((x) => x.id === r.id);
    if (o && r.value.trim() && r.value.trim() !== o.name) dw.ctl.commit([{ ...o, name: r.value.trim().slice(0, 100) }]);
  };
  return (
    <section className="rc-sheet-find rc-draw-panel rc-glass rc-glass--strong" role="dialog" aria-modal="false" aria-labelledby="rc-draw-pane-title"
      onKeyDown={(e) => { if (e.key === 'Escape' && !renaming) { e.stopPropagation(); onClose(); } }}>
      <div className="rc-sheet-find__head">
        <h2 id="rc-draw-pane-title" className="rc-card__title">{p.title}</h2>
        <button type="button" className="rc-sheet-tool" aria-label={t.sheets.close} onClick={onClose}><X size={16} /></button>
      </div>
      <div className="rc-sheet-find__actions">
        <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={ro || !list.length} onClick={() => dw.setHidden(list.map((o) => o.id), false)}>{p.showAll}</button>
        <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={ro || !list.length} onClick={() => dw.setHidden(list.map((o) => o.id), true)}>{p.hideAll}</button>
        <button type="button" className="rc-sheet-tool" aria-label={p.up} title={p.up} disabled={ro || !dw.chosen.length} onClick={() => dw.order('forward')}><ArrowUp size={16} /></button>
        <button type="button" className="rc-sheet-tool" aria-label={p.down} title={p.down} disabled={ro || !dw.chosen.length} onClick={() => dw.order('backward')}><ArrowDown size={16} /></button>
      </div>
      {!list.length && <p className="rc-sheet-find__status">{d.noObjects}</p>}
      {list.length > 0 && (
        <ul className="rc-draw-pane" aria-label={p.list}>
          {list.map((o) => {
            const sel = dw.ctl.selected.has(o.id);
            return (
              <li key={o.id} className={`rc-draw-pane__row${sel ? ' is-selected' : ''}${o.hidden ? ' is-hidden' : ''}${o.group ? ' is-grouped' : ''}`}>
                {renaming?.id === o.id ? (
                  <input className="rc-input rc-draw-pane__rename" aria-label={p.rename} value={renaming.value} autoFocus maxLength={100}
                    onChange={(e) => setRenaming({ id: o.id, value: e.target.value })} onBlur={rename}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') rename();
                      if (e.key === 'Escape') { e.stopPropagation(); setRenaming(null); }
                    }} />
                ) : (
                  <button type="button" className="rc-draw-pane__name" aria-pressed={sel}
                    onClick={(e) => dw.ctl.select([o.id], e.ctrlKey || e.metaKey || e.shiftKey ? 'toggle' : 'replace')}
                    onDoubleClick={() => !ro && setRenaming({ id: o.id, value: o.name })}
                    onKeyDown={(e) => { if (e.key === 'F2' && !ro) { e.preventDefault(); setRenaming({ id: o.id, value: o.name }); } }}>
                    {o.name}
                  </button>
                )}
                <button type="button" className="rc-sheet-tool" disabled={ro} aria-pressed={!o.hidden}
                  aria-label={interpolate(o.hidden ? p.show : p.hide, { name: o.name })} title={interpolate(o.hidden ? p.show : p.hide, { name: o.name })}
                  onClick={() => dw.setHidden([o.id], !o.hidden)}>
                  {o.hidden ? <EyeOff size={15} /> : <Eye size={15} />}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
