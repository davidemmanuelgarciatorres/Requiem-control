import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { usePreferences } from '../../app/preferences';
import { ApiError } from '../../lib/api';
import { interpolate } from '../../lib/format';
import { Modal } from './Chrome';
import { CfIconRow } from './CondIcons';
import {
  BAR_COLORS, barSpec, COLOR_SCALES, ICON_GROUPS, iconSpec, PERIODS, scaleSpec, STYLE_PRESETS, type CfPeriod, type CfSpec, type CfType,
  type CondStyle, type StylePresetId,
} from './model/condformat';

/** Reglas rápidas de «Resaltar reglas de celdas» y «Reglas superiores e inferiores» (cada una abre su cuadro). */
export type QuickKind = 'gt' | 'lt' | 'between' | 'eq' | 'text' | 'date' | 'duplicate' | 'top10' | 'top10pct' | 'bottom10' | 'bottom10pct' | 'aboveAvg' | 'belowAvg';
const HIGHLIGHT: QuickKind[] = ['gt', 'lt', 'between', 'eq', 'text', 'date', 'duplicate'];
const TOP: QuickKind[] = ['top10', 'top10pct', 'bottom10', 'bottom10pct', 'aboveAvg', 'belowAvg'];
type Page = 'root' | 'highlight' | 'top' | 'bars' | 'scales' | 'icons' | 'clear';

/**
 * Inicio → Formato condicional: las mismas opciones que el menú de Excel, en un cuadro que se recorre por partes (en el
 * teléfono no hay submenús que se abran al pasar el puntero). Las galerías (barras, escalas e iconos) aplican la regla
 * a la selección al momento; las reglas rápidas abren su cuadro.
 */
export function CondFormatMenu(p: {
  onQuick: (kind: QuickKind) => void;
  onApply: (spec: CfSpec) => void;
  onNewRule: (type?: CfType) => void;
  onClear: (where: 'selection' | 'sheet') => void;
  onManage: () => void;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.condFormat;
  const [page, setPage] = useState<Page>('root');
  const body = useRef<HTMLDivElement>(null);
  const first = useRef(true);
  useEffect(() => {
    // Al entrar o salir de una parte, el foco va a su primera opción (al abrir lo pone el cuadro).
    if (first.current) {
      first.current = false;
      return;
    }
    body.current?.querySelector<HTMLElement>('button')?.focus();
  }, [page]);

  const item = (label: ReactNode, onClick: () => void, more = false, key?: string) => (
    <li key={key}>
      <button type="button" className="rc-sheet-pop__item" onClick={onClick}>
        <span>{label}</span>
        {more && <ChevronRight size={14} aria-hidden="true" />}
      </button>
    </li>
  );
  const moreRules = (type: CfType) => item(s.more, () => p.onNewRule(type));
  const title = page === 'root' ? s.title : s.groups[page];

  return (
    <Modal title={title} onClose={p.onClose}>
      <div ref={body} className="rc-cf-menu">
        {page !== 'root' && (
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm rc-cf-menu__back" onClick={() => setPage('root')}>
            <ChevronLeft size={14} aria-hidden="true" /> {s.back}
          </button>
        )}
        {page === 'root' && (
          <>
            <ul className="rc-cf-menu__list">
              {(['highlight', 'top', 'bars', 'scales', 'icons'] as const).map((g) => item(s.groups[g], () => setPage(g), true, g))}
            </ul>
            <div role="separator" className="rc-sheet-menu__sep" />
            <ul className="rc-cf-menu__list">
              {item(s.newRule, () => p.onNewRule(), false, 'new')}
              {item(s.groups.clear, () => setPage('clear'), true, 'clear')}
              {item(s.manage, p.onManage, false, 'manage')}
            </ul>
          </>
        )}
        {page === 'highlight' && (
          <ul className="rc-cf-menu__list">
            {HIGHLIGHT.map((k) => item(s.quick[k], () => p.onQuick(k), false, k))}
            {moreRules('cell')}
          </ul>
        )}
        {page === 'top' && (
          <ul className="rc-cf-menu__list">
            {TOP.map((k) => item(s.quick[k], () => p.onQuick(k), false, k))}
            {moreRules('top')}
          </ul>
        )}
        {page === 'bars' && (
          <>
            {([['gradient', true], ['solid', false]] as const).map(([fill, gradient]) => (
              <section key={fill} className="rc-cf-menu__group" aria-label={s[fill]}>
                <h3 className="rc-field__label">{s[fill]}</h3>
                <div className="rc-cf-gallery">
                  {BAR_COLORS.map(({ id, color }) => {
                    const label = interpolate(s.barLabel, { fill: s[fill], color: s.barColors[id] });
                    return (
                      <button key={id} type="button" className="rc-cf-gallery__item" aria-label={label} title={label} onClick={() => p.onApply(barSpec(color, gradient))}>
                        <BarSwatch color={color} gradient={gradient} />
                      </button>
                    );
                  })}
                </div>
              </section>
            ))}
            <ul className="rc-cf-menu__list">{moreRules('bar')}</ul>
          </>
        )}
        {page === 'scales' && (
          <>
            <p className="rc-list__meta">{s.scaleHint}</p>
            <div className="rc-cf-gallery rc-cf-gallery--scales">
              {COLOR_SCALES.map(({ id, colors }) => {
                const label = interpolate(s.scaleLabel, { name: s.scaleNames[id] });
                return (
                  <button key={id} type="button" className="rc-cf-gallery__item" aria-label={label} title={label} onClick={() => p.onApply(scaleSpec(colors))}>
                    <span className="rc-cf-swatch rc-cf-swatch--scale" style={{ background: `linear-gradient(to bottom, ${colors.join(', ')})` }} />
                  </button>
                );
              })}
            </div>
            <ul className="rc-cf-menu__list">{moreRules('scale')}</ul>
          </>
        )}
        {page === 'icons' && (
          <>
            {ICON_GROUPS.map((g) => (
              <section key={g.id} className="rc-cf-menu__group" aria-label={s.iconGroups[g.id]}>
                <h3 className="rc-field__label">{s.iconGroups[g.id]}</h3>
                <div className="rc-cf-gallery rc-cf-gallery--icons">
                  {g.sets.map((set) => {
                    const label = interpolate(s.iconLabel, { name: s.iconSets[set] });
                    return (
                      <button key={set} type="button" className="rc-cf-gallery__item" aria-label={label} title={label} onClick={() => p.onApply(iconSpec(set))}>
                        <CfIconRow set={set} />
                      </button>
                    );
                  })}
                </div>
              </section>
            ))}
            <ul className="rc-cf-menu__list">{moreRules('icons')}</ul>
          </>
        )}
        {page === 'clear' && (
          <ul className="rc-cf-menu__list">
            {item(s.clearSelection, () => p.onClear('selection'), false, 'sel')}
            {item(s.clearSheet, () => p.onClear('sheet'), false, 'sheet')}
          </ul>
        )}
      </div>
    </Modal>
  );
}

/** Tres barras de largo distinto, como el dibujo de la galería. */
function BarSwatch({ color, gradient }: { color: string; gradient: boolean }) {
  const fill = gradient ? `linear-gradient(to right, ${color}, color-mix(in srgb, ${color} 22%, transparent))` : color;
  return (
    <span className="rc-cf-swatch rc-cf-swatch--bars" aria-hidden="true">
      {[0.9, 0.55, 0.3].map((w) => (
        <span key={w} style={{ width: `${w * 100}%`, background: fill, borderColor: gradient ? color : 'transparent' }} />
      ))}
    </span>
  );
}

/** La muestra del formato de una regla («AaBbCcYyZz» con relleno, fuente y bordes). */
export function StyleSample({ style, text, empty }: { style: CondStyle | null | undefined; text: string; empty?: string }) {
  if (!style || !Object.keys(style).length) return <span className="rc-cf-sample is-empty">{empty ?? text}</span>;
  const side = (b: CondStyle['bt']) => (b ? `${b.s === 'double' ? '3px double' : b.s === 'thick' ? '3px solid' : b.s === 'medium' ? '2px solid' : `1px ${b.s === 'dashed' ? 'dashed' : b.s === 'dotted' ? 'dotted' : 'solid'}`} ${b.c}` : undefined);
  const deco = [style.u ? 'underline' : '', style.s ? 'line-through' : ''].filter(Boolean).join(' ');
  return (
    <span className="rc-cf-sample" style={{
      fontWeight: style.b ? 700 : style.b === false ? 400 : undefined, fontStyle: style.i ? 'italic' : style.i === false ? 'normal' : undefined,
      textDecoration: deco || undefined, textDecorationStyle: style.u === 'double' ? 'double' : undefined, color: style.fc, background: style.bg,
      borderTop: side(style.bt), borderBottom: side(style.bb), borderLeft: side(style.bl), borderRight: side(style.br),
    }}>{text}</span>
  );
}

/** El formato elegido en un cuadro rápido: uno de los predefinidos o el de «Formato personalizado…». */
export const presetStyle = (id: StylePresetId): CondStyle => ({ ...STYLE_PRESETS.find((x) => x.id === id)!.style });

type Values = { f1: string; f2: string; period: CfPeriod; dup: 'duplicate' | 'unique'; rank: string; preset: StylePresetId };

/** La regla de un cuadro rápido con lo que se escribió. */
export function quickSpec(kind: QuickKind, v: Values, style: CondStyle): CfSpec {
  switch (kind) {
    case 'gt': case 'lt': case 'eq': return { type: 'cell', op: kind, f1: v.f1.trim(), style };
    case 'between': return { type: 'cell', op: 'between', f1: v.f1.trim(), f2: v.f2.trim(), style };
    case 'text': return { type: 'text', op: 'contains', f1: v.f1, style };
    case 'date': return { type: 'date', period: v.period, style };
    case 'duplicate': return { type: v.dup, style };
    case 'top10': case 'top10pct': case 'bottom10': case 'bottom10pct':
      return { type: 'top', rank: Number(v.rank), percent: kind.endsWith('pct'), bottom: kind.startsWith('bottom'), style };
    case 'aboveAvg': case 'belowAvg': return { type: 'average', below: kind === 'belowAvg', equal: false, std_dev: 0, style };
  }
}

/**
 * Cuadro de una regla rápida (Mayor que…, Entre…, 10 superiores…): el valor y uno de los formatos predefinidos, como
 * Excel. «Formato personalizado…» sigue en el cuadro completo de la regla con lo que ya se escribió.
 */
export function CondQuickDialog(p: {
  kind: QuickKind;
  cell: string;
  save: (spec: CfSpec) => Promise<void>;
  onCustom: (spec: CfSpec) => void;
  describeError: (e: unknown) => string;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.condFormat;
  const uid = useId();
  const { kind } = p;
  const [v, setV] = useState<Values>({ f1: '', f2: '', period: 'today', dup: 'duplicate', rank: '10', preset: 'redFill' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ field: string | null; text: string } | null>(null);
  const set = (patch: Partial<Values>) => {
    setV((x) => ({ ...x, ...patch }));
    setError(null);
  };
  const fields: ('f1' | 'f2')[] = kind === 'between' ? ['f1', 'f2'] : ['gt', 'lt', 'eq', 'text'].includes(kind) ? ['f1'] : [];
  const isTop = kind.startsWith('top') || kind.startsWith('bottom');

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (busy) return;
    const missing = fields.find((f) => !v[f].trim()) ?? (isTop && !v.rank.trim() ? 'rank' : undefined);
    if (missing) {
      setError({ field: missing, text: (t.sheets.errors as Record<string, string>)['cond_format.missing_value'] ?? '' });
      document.getElementById(`${uid}-${missing}`)?.focus();
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await p.save(quickSpec(kind, v, presetStyle(v.preset)));
      p.onClose();
    } catch (err) {
      const field = err instanceof ApiError && typeof err.extra.field === 'string' ? err.extra.field : null;
      setError({ field, text: p.describeError(err) });
      if (field) document.getElementById(`${uid}-${field}`)?.focus();
    } finally {
      setBusy(false);
    }
  };

  const fieldError = (field: string) => (error?.field === field ? error : null);
  const input = (field: 'f1' | 'f2' | 'rank', label: string, extra?: { type?: string; min?: number; max?: number }) => {
    const bad = fieldError(field);
    return (
      <div className="rc-field">
        <label className="rc-field__label" htmlFor={`${uid}-${field}`}>{label}</label>
        <input id={`${uid}-${field}`} className="rc-input" value={v[field]} spellCheck={false} autoComplete="off" inputMode={extra?.type === 'number' ? 'numeric' : undefined}
          type={extra?.type ?? 'text'} min={extra?.min} max={extra?.max} aria-invalid={bad ? true : undefined}
          aria-describedby={bad ? `${uid}-${field}-error` : fields.length ? `${uid}-hint` : undefined}
          onChange={(e) => set({ [field]: e.target.value })} />
        {bad && <span id={`${uid}-${field}-error`} className="rc-form__error" role="alert">{bad.text}</span>}
      </div>
    );
  };
  const formId = `${uid}-form`;

  return (
    <Modal title={s.quickTitles[kind]} onClose={p.onClose} footer={
      <span className="rc-sheet-filter__foot-actions">
        <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={p.onClose}>{t.sheets.cancel}</button>
        <button type="submit" form={formId} className="rc-btn rc-btn--primary rc-btn--sm" disabled={busy}>{s.ok}</button>
      </span>
    }>
      <form id={formId} className="rc-form" onSubmit={(e) => void submit(e)} aria-busy={busy} noValidate>
        <p>{s.quickIntro[kind]}</p>
        {kind === 'between' ? (
          <div className="rc-sheet-filter__pair">
            {input('f1', s.from)}
            {input('f2', s.to)}
          </div>
        ) : fields.length ? input('f1', s.value) : null}
        {kind === 'date' && (
          <label className="rc-field">
            <span className="rc-field__label">{s.period}</span>
            <select className="rc-input" value={v.period} onChange={(e) => set({ period: e.target.value as CfPeriod })}>
              {PERIODS.map((x) => <option key={x} value={x}>{s.periods[x]}</option>)}
            </select>
          </label>
        )}
        {kind === 'duplicate' && (
          <label className="rc-field">
            <span className="rc-field__label">{s.uniqueLabel}</span>
            <select className="rc-input" value={v.dup} onChange={(e) => set({ dup: e.target.value as Values['dup'] })}>
              <option value="duplicate">{s.dupKinds.duplicate}</option>
              <option value="unique">{s.dupKinds.unique}</option>
            </select>
          </label>
        )}
        {isTop && input('rank', s.count, { type: 'number', min: 1, max: kind.endsWith('pct') ? 100 : 1000 })}
        {fields.length > 0 && <p id={`${uid}-hint`} className="rc-list__meta">{s.valueHint} {interpolate(s.relativeTo, { cell: p.cell })}</p>}
        <label className="rc-field">
          <span className="rc-field__label">{s.with}</span>
          <select className="rc-input" value={v.preset} onChange={(e) => {
            if (e.target.value === 'custom') p.onCustom(quickSpec(kind, v, presetStyle(v.preset)));
            else set({ preset: e.target.value as StylePresetId });
          }}>
            {STYLE_PRESETS.map((x) => <option key={x.id} value={x.id}>{s.presets[x.id]}</option>)}
            <option value="custom">{s.presets.custom}</option>
          </select>
        </label>
        <div className="rc-cf-preview">
          <span className="rc-field__label">{s.preview}</span>
          <StyleSample style={presetStyle(v.preset)} text={s.sample} />
        </div>
        {error && !error.field && <p className="rc-form__error" role="alert">{error.text}</p>}
      </form>
    </Modal>
  );
}
