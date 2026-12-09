import { useId, useState, type FormEvent, type ReactNode } from 'react';
import { usePreferences } from '../../app/preferences';
import { ApiError } from '../../lib/api';
import { interpolate } from '../../lib/format';
import { Modal } from './Chrome';
import { CfIcon, CfIconRow } from './CondIcons';
import { StyleSample } from './CondFormatMenu';
import {
  averageOption, averagePatch, AVERAGE_OPTIONS, blankSpec, CELL_OPS, cleanSpec, DEFAULT_BAR, defaultThresholds, ICON_SETS, iconCount, missingField,
  needsValue, PERIODS, STYLE_TYPES, TEXT_OPS, twoValues, withScaleSize, type AverageOption, type CfBar, type CfCellOp, type CfIcons, type CfPeriod,
  type CfPoint, type CfSpec, type CfTextOp, type CfThreshold, type CfType, type CondStyle, type IconSetName, type PointKind, type ThresholdKind,
} from './model/condformat';
import { NUMBER_FORMATS } from './model/numfmt';
import type { BorderSide } from './model/types';

type Group = 'values' | 'contains' | 'top' | 'average' | 'unique' | 'formula';
const GROUPS: Group[] = ['values', 'contains', 'top', 'average', 'unique', 'formula'];
const GROUP_OF: Record<CfType, Group> = {
  scale: 'values', bar: 'values', icons: 'values', cell: 'contains', text: 'contains', date: 'contains', blanks: 'contains', no_blanks: 'contains',
  errors: 'contains', no_errors: 'contains', top: 'top', average: 'average', duplicate: 'unique', unique: 'unique', formula: 'formula',
};
const FIRST_OF: Record<Group, CfType> = { values: 'scale', contains: 'cell', top: 'top', average: 'average', unique: 'duplicate', formula: 'formula' };
const CONTAINS: CfType[] = ['cell', 'text', 'date', 'blanks', 'no_blanks', 'errors', 'no_errors'];
type Visual = 'scale2' | 'scale3' | 'bar' | 'icons';
const VISUALS: Visual[] = ['scale2', 'scale3', 'bar', 'icons'];
const THRESHOLD_KINDS: ThresholdKind[] = ['num', 'percent', 'percentile', 'formula'];

/** Lo que se ve de una regla: la muestra del formato, la escala, la barra o los iconos. */
export function RulePreview({ spec, sample, empty }: { spec: CfSpec; sample: string; empty: string }) {
  if (spec.type === 'scale') {
    // De izquierda a derecha: del valor más bajo al más alto.
    const colors = (spec.scale ?? []).map((x) => x.color ?? 'transparent');
    return <span className="rc-cf-swatch rc-cf-swatch--strip" aria-hidden="true" style={{ background: `linear-gradient(to right, ${colors.join(', ')})` }} />;
  }
  if (spec.type === 'bar') {
    const bar = spec.bar ?? DEFAULT_BAR;
    const fill = bar.gradient ? `linear-gradient(to right, ${bar.color}, color-mix(in srgb, ${bar.color} 22%, transparent))` : bar.color;
    return <span className="rc-cf-swatch rc-cf-swatch--strip" aria-hidden="true"><span style={{ width: '70%', background: fill, borderColor: bar.gradient ? bar.color : 'transparent' }} /></span>;
  }
  if (spec.type === 'icons' && spec.icons) {
    const n = iconCount(spec.icons.set);
    const order = Array.from({ length: n }, (_, k) => (spec.icons!.reverse ? k : n - 1 - k));
    return <span className="rc-cf-iconrow" aria-hidden="true">{order.map((i) => <CfIcon key={i} set={spec.icons!.set} i={i} />)}</span>;
  }
  return <StyleSample style={spec.style} text={sample} empty={empty} />;
}

/** Un color que se puede dejar sin elegir (casilla «Usar color» + selector). */
function ColorField({ label, value, onChange, optional = true, fallback = '#FFC7CE' }: {
  label: string; value: string | undefined | null; onChange: (c: string | undefined) => void; optional?: boolean; fallback?: string;
}) {
  const { t } = usePreferences();
  const uid = useId();
  const on = !!value;
  return (
    <div className="rc-cf-color">
      {optional ? (
        <label className="rc-check">
          <input type="checkbox" checked={on} onChange={(e) => onChange(e.target.checked ? value || fallback : undefined)} /> {label}
        </label>
      ) : <label className="rc-field__label" htmlFor={uid}>{label}</label>}
      <input id={optional ? undefined : uid} type="color" className="rc-cf-color__input" value={(value ?? '#FFFFFF').toLowerCase()} disabled={!on && optional}
        aria-label={optional ? `${label}: ${t.sheets.condFormat.color}` : undefined} onChange={(e) => onChange(e.target.value.toUpperCase())} />
    </div>
  );
}

/** El formato de la regla (como «Formato de celdas» de Excel en el formato condicional: sin fuente ni tamaño). */
function StyleEditor({ style, onChange }: { style: CondStyle | null | undefined; onChange: (s: CondStyle | null) => void }) {
  const { t } = usePreferences();
  const s = t.sheets.condFormat;
  const st = style ?? {};
  const patch = (x: Partial<Record<keyof CondStyle, unknown>>) => {
    const next: Record<string, unknown> = { ...st, ...x };
    for (const k of Object.keys(next)) if (next[k] === undefined) delete next[k];
    onChange(Object.keys(next).length ? (next as CondStyle) : null);
  };
  const fontStyle = st.b === undefined && st.i === undefined ? 'keep' : st.b && st.i ? 'boldItalic' : st.b ? 'bold' : st.i ? 'italic' : 'regular';
  const FONT = { keep: {}, regular: { b: false, i: false }, italic: { b: false, i: true }, bold: { b: true, i: false }, boldItalic: { b: true, i: true } } as const;
  const presetFormats = Object.values(NUMBER_FORMATS) as string[];
  const border = st.bt && st.bb && st.bl && st.br ? 'outline' : st.bb && !st.bt && !st.bl && !st.br ? 'bottom' : 'keep';
  const borderColor = st.bb?.c ?? '#E5484D';
  const setBorder = (kind: 'keep' | 'outline' | 'bottom', color = borderColor) => {
    const line: BorderSide = { s: 'thin', c: color };
    if (kind === 'keep') patch({ bt: undefined, bb: undefined, bl: undefined, br: undefined });
    else if (kind === 'bottom') patch({ bt: undefined, bb: line, bl: undefined, br: undefined });
    else patch({ bt: line, bb: line, bl: line, br: line });
  };
  return (
    <fieldset className="rc-cf-style">
      <legend className="rc-field__label">{s.format}</legend>
      <div className="rc-sheet-filter__pair">
        <label className="rc-field">
          <span className="rc-field__label">{s.fontStyle}</span>
          <select className="rc-input" value={fontStyle} onChange={(e) => patch({ ...FONT[e.target.value as keyof typeof FONT], ...(e.target.value === 'keep' ? { b: undefined, i: undefined } : {}) })}>
            {(['keep', 'regular', 'italic', 'bold', 'boldItalic'] as const).map((k) => <option key={k} value={k}>{s.fontStyles[k]}</option>)}
          </select>
        </label>
        <label className="rc-field">
          <span className="rc-field__label">{s.underline}</span>
          <select className="rc-input" value={st.u ?? 'keep'} onChange={(e) => patch({ u: e.target.value === 'keep' ? undefined : e.target.value })}>
            {(['keep', 'single', 'double'] as const).map((k) => <option key={k} value={k}>{s.underlines[k]}</option>)}
          </select>
        </label>
      </div>
      <label className="rc-check"><input type="checkbox" checked={!!st.s} onChange={(e) => patch({ s: e.target.checked ? true : undefined })} /> {s.strike}</label>
      <div className="rc-sheet-filter__pair">
        <ColorField label={s.fontColor} value={st.fc} fallback="#9C0006" onChange={(c) => patch({ fc: c })} />
        <ColorField label={s.fillColor} value={st.bg} onChange={(c) => patch({ bg: c })} />
      </div>
      <div className="rc-sheet-filter__pair">
        <label className="rc-field">
          <span className="rc-field__label">{s.border}</span>
          <select className="rc-input" value={border} onChange={(e) => setBorder(e.target.value as 'keep' | 'outline' | 'bottom')}>
            {(['keep', 'outline', 'bottom'] as const).map((k) => <option key={k} value={k}>{s.borders[k]}</option>)}
          </select>
        </label>
        {border !== 'keep' && <ColorField label={s.borderColor} value={borderColor} optional={false} onChange={(c) => setBorder(border, c ?? borderColor)} />}
      </div>
      <label className="rc-field">
        <span className="rc-field__label">{s.numberFormat}</span>
        <select className="rc-input" value={st.nf ?? ''} onChange={(e) => patch({ nf: e.target.value || undefined })}>
          <option value="">{s.numberKeep}</option>
          {(Object.keys(NUMBER_FORMATS) as (keyof typeof NUMBER_FORMATS)[]).map((k) => (
            <option key={k} value={NUMBER_FORMATS[k]}>{t.sheets.numberFormats[k]}</option>
          ))}
          {st.nf && !presetFormats.includes(st.nf) && <option value={st.nf}>{st.nf}</option>}
        </select>
      </label>
      <div>
        <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={() => onChange(null)}>{s.clearFormat}</button>
      </div>
    </fieldset>
  );
}

/** Un punto de una escala o un extremo de una barra: tipo, valor y (en las escalas) color. */
function PointRow({ label, point, kinds, withColor, onChange, idPrefix }: {
  label: string; point: CfPoint; kinds: PointKind[]; withColor: boolean; onChange: (p: CfPoint) => void; idPrefix: string;
}) {
  const { t } = usePreferences();
  const s = t.sheets.condFormat;
  return (
    <fieldset className="rc-cf-point">
      <legend className="rc-field__label">{label}</legend>
      <label className="rc-field">
        <span className="rc-field__label">{s.kind}</span>
        <select className="rc-input" value={point.kind} onChange={(e) => {
          const kind = e.target.value as PointKind;
          onChange({ ...point, kind, value: needsValue(kind) ? point.value ?? (kind === 'percent' || kind === 'percentile' ? '50' : '') : null });
        }}>
          {kinds.map((k) => <option key={k} value={k}>{s.points[k]}</option>)}
        </select>
      </label>
      <label className="rc-field">
        <span className="rc-field__label">{s.value}</span>
        <input id={`${idPrefix}-value`} className="rc-input" value={needsValue(point.kind) ? point.value ?? '' : ''} disabled={!needsValue(point.kind)}
          placeholder={needsValue(point.kind) ? undefined : `(${s.points[point.kind]})`}
          spellCheck={false} autoComplete="off" onChange={(e) => onChange({ ...point, value: e.target.value })} />
      </label>
      {withColor && <ColorField label={s.color} value={point.color ?? '#FFFFFF'} optional={false} onChange={(c) => onChange({ ...point, color: c ?? point.color ?? null })} />}
    </fieldset>
  );
}

/**
 * «Nueva regla de formato» y «Editar regla de formato», como Excel: el tipo de regla, su descripción y el formato. Las
 * fórmulas se escriben desde la celda activa (`cell`); el servidor revisa la regla al guardarla.
 */
export function CondRuleDialog(p: {
  mode: 'new' | 'edit';
  initial: CfSpec;
  cell: string;
  save: (spec: CfSpec) => Promise<void>;
  describeError: (e: unknown) => string;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.condFormat;
  const uid = useId();
  const [v, setV] = useState<CfSpec>(p.initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ field: string | null; text: string } | null>(null);
  const group = GROUP_OF[v.type];
  const set = (patch: Partial<CfSpec>) => {
    setV((x) => ({ ...x, ...patch }));
    setError(null);
  };
  /** Otro tipo: empieza vacío, pero el formato elegido se conserva entre tipos que dan formato. */
  const setType = (type: CfType) => {
    const next = blankSpec(type);
    setV((x) => ({ ...next, ...(STYLE_TYPES.has(type) && STYLE_TYPES.has(x.type) ? { style: x.style ?? null, stop: x.stop } : {}) }));
    setError(null);
  };
  const visual: Visual = v.type === 'bar' ? 'bar' : v.type === 'icons' ? 'icons' : (v.scale?.length ?? 2) === 3 ? 'scale3' : 'scale2';
  const setVisual = (x: Visual) => {
    if (x === 'bar' || x === 'icons') setType(x);
    else set({ type: 'scale', scale: withScaleSize(v.type === 'scale' && v.scale ? v.scale : blankSpec('scale').scale ?? [], x === 'scale3' ? 3 : 2) });
  };
  const errorFor = (field: string) => (error?.field === field ? <span id={`${uid}-${field}-error`} className="rc-form__error" role="alert">{error.text}</span> : null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (busy) return;
    const missing = missingField(v);
    if (missing) {
      setError({ field: missing, text: (t.sheets.errors as Record<string, string>)['cond_format.missing_value'] ?? '' });
      document.getElementById(`${uid}-${missing}`)?.focus();
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await p.save(cleanSpec(v));
      p.onClose();
    } catch (err) {
      const field = err instanceof ApiError && typeof err.extra.field === 'string' ? err.extra.field : null;
      setError({ field, text: p.describeError(err) });
    } finally {
      setBusy(false);
    }
  };

  const textInput = (field: 'f1' | 'f2', label: string, hint?: string) => (
    <div className="rc-field">
      <label className="rc-field__label" htmlFor={`${uid}-${field}`}>{label}</label>
      <input id={`${uid}-${field}`} className="rc-input" value={v[field] ?? ''} spellCheck={false} autoComplete="off" maxLength={8192}
        aria-invalid={error?.field === field || undefined} aria-describedby={error?.field === field ? `${uid}-${field}-error` : hint ? `${uid}-hint` : undefined}
        onChange={(e) => set({ [field]: e.target.value })} />
      {errorFor(field)}
    </div>
  );
  const relative = <p id={`${uid}-hint`} className="rc-list__meta">{v.type === 'formula' ? s.formulaHint : s.valueHint} {interpolate(s.relativeTo, { cell: p.cell })}</p>;

  let description: ReactNode;
  if (group === 'values') {
    description = (
      <>
        <label className="rc-field">
          <span className="rc-field__label">{s.formatStyle}</span>
          <select className="rc-input" value={visual} onChange={(e) => setVisual(e.target.value as Visual)}>
            {VISUALS.map((x) => <option key={x} value={x}>{s.visualStyles[x]}</option>)}
          </select>
        </label>
        {v.type === 'scale' && <ScaleEditor points={v.scale ?? []} onChange={(scale) => set({ scale })} uid={uid} />}
        {v.type === 'bar' && <BarEditor bar={v.bar ?? DEFAULT_BAR} onChange={(bar) => set({ bar })} uid={uid} />}
        {v.type === 'icons' && v.icons && <IconsEditor icons={v.icons} onChange={(icons) => set({ icons })} uid={uid} />}
        {error && ['scale', 'bar', 'icons'].includes(error.field ?? '') && <p className="rc-form__error" role="alert">{error.text}</p>}
        {[...(v.scale ?? []), v.bar?.low, v.bar?.high].some((x) => x?.kind === 'formula') && relative}
      </>
    );
  } else if (group === 'contains') {
    description = (
      <>
        <label className="rc-field">
          <span className="rc-field__label">{s.kind}</span>
          <select className="rc-input" value={v.type} onChange={(e) => setType(e.target.value as CfType)}>
            {CONTAINS.map((x) => <option key={x} value={x}>{s.containsKinds[x as keyof typeof s.containsKinds]}</option>)}
          </select>
        </label>
        {v.type === 'cell' && (
          <>
            <label className="rc-field">
              <span className="rc-field__label">{s.comparison}</span>
              <select className="rc-input" value={v.op ?? 'between'} onChange={(e) => set({ op: e.target.value as CfCellOp })}>
                {CELL_OPS.map((o) => <option key={o} value={o}>{s.cellOps[o]}</option>)}
              </select>
            </label>
            {twoValues(v.op) ? (
              <div className="rc-sheet-filter__pair">{textInput('f1', s.from, 'hint')}{textInput('f2', s.to, 'hint')}</div>
            ) : textInput('f1', s.value, 'hint')}
            {relative}
          </>
        )}
        {v.type === 'text' && (
          <>
            <label className="rc-field">
              <span className="rc-field__label">{s.comparison}</span>
              <select className="rc-input" value={v.op ?? 'contains'} onChange={(e) => set({ op: e.target.value as CfTextOp })}>
                {TEXT_OPS.map((o) => <option key={o} value={o}>{s.textOps[o]}</option>)}
              </select>
            </label>
            {textInput('f1', s.value, 'hint')}
            {relative}
          </>
        )}
        {v.type === 'date' && (
          <label className="rc-field">
            <span className="rc-field__label">{s.period}</span>
            <select className="rc-input" value={v.period ?? 'today'} onChange={(e) => set({ period: e.target.value as CfPeriod })}>
              {PERIODS.map((x) => <option key={x} value={x}>{s.periods[x]}</option>)}
            </select>
          </label>
        )}
      </>
    );
  } else if (group === 'top') {
    description = (
      <>
        <div className="rc-sheet-filter__pair">
          <label className="rc-field">
            <span className="rc-field__label">{s.rangePart}</span>
            <select className="rc-input" value={v.bottom ? 'bottom' : 'top'} onChange={(e) => set({ bottom: e.target.value === 'bottom' })}>
              <option value="top">{s.topBottom.top}</option>
              <option value="bottom">{s.topBottom.bottom}</option>
            </select>
          </label>
          <div className="rc-field">
            <label className="rc-field__label" htmlFor={`${uid}-rank`}>{s.count}</label>
            <input id={`${uid}-rank`} className="rc-input" type="number" inputMode="numeric" min={1} max={v.percent ? 100 : 1000} value={v.rank ?? ''}
              aria-invalid={error?.field === 'rank' || undefined} aria-describedby={error?.field === 'rank' ? `${uid}-rank-error` : undefined}
              onChange={(e) => set({ rank: e.target.value === '' ? null : Math.trunc(Number(e.target.value)) })} />
            {errorFor('rank')}
          </div>
        </div>
        <label className="rc-check"><input type="checkbox" checked={!!v.percent} onChange={(e) => set({ percent: e.target.checked })} /> {s.percentOfRange}</label>
      </>
    );
  } else if (group === 'average') {
    description = (
      <label className="rc-field">
        <span className="rc-field__label">{s.averageLabel}</span>
        <select className="rc-input" value={averageOption(v)} onChange={(e) => set(averagePatch(e.target.value as AverageOption))}>
          {AVERAGE_OPTIONS.map(([id]) => <option key={id} value={id}>{s.averageOpts[id]}</option>)}
        </select>
      </label>
    );
  } else if (group === 'unique') {
    description = (
      <label className="rc-field">
        <span className="rc-field__label">{s.uniqueLabel}</span>
        <select className="rc-input" value={v.type} onChange={(e) => set({ type: e.target.value as CfType })}>
          <option value="duplicate">{s.dupKinds.duplicate}</option>
          <option value="unique">{s.dupKinds.unique}</option>
        </select>
      </label>
    );
  } else {
    description = (
      <>
        {textInput('f1', s.formulaLabel, 'hint')}
        {relative}
      </>
    );
  }

  const formId = `${uid}-form`;
  return (
    <Modal wide title={s.ruleTitle[p.mode]} onClose={p.onClose} footer={
      <span className="rc-sheet-filter__foot-actions">
        <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={p.onClose}>{t.sheets.cancel}</button>
        <button type="submit" form={formId} className="rc-btn rc-btn--primary rc-btn--sm" disabled={busy}>{s.ok}</button>
      </span>
    }>
      <form id={formId} className="rc-form rc-cf-rule" onSubmit={(e) => void submit(e)} aria-busy={busy} noValidate>
        <label className="rc-field">
          <span className="rc-field__label">{s.selectType}</span>
          <select className="rc-input" value={group} onChange={(e) => setType(FIRST_OF[e.target.value as Group])}>
            {GROUPS.map((g) => <option key={g} value={g}>{s.ruleKinds[g]}</option>)}
          </select>
        </label>
        <fieldset className="rc-cf-rule__desc">
          <legend className="rc-field__label">{s.description}</legend>
          {description}
        </fieldset>
        {STYLE_TYPES.has(v.type) && <StyleEditor style={v.style} onChange={(style) => set({ style })} />}
        <div className="rc-cf-preview">
          <span className="rc-field__label">{s.preview}</span>
          <RulePreview spec={v} sample={s.sample} empty={s.noFormat} />
        </div>
        {error && !['f1', 'f2', 'rank', 'scale', 'bar', 'icons'].includes(error.field ?? '') && <p className="rc-form__error" role="alert">{error.text}</p>}
      </form>
    </Modal>
  );
}

function ScaleEditor({ points, onChange, uid }: { points: CfPoint[]; onChange: (p: CfPoint[]) => void; uid: string }) {
  const { t } = usePreferences();
  const s = t.sheets.condFormat;
  const three = points.length === 3;
  const kindsAt = (i: number): PointKind[] =>
    i === 0 ? ['min', 'num', 'percent', 'percentile', 'formula'] : i === points.length - 1 ? ['max', 'num', 'percent', 'percentile', 'formula'] : ['num', 'percent', 'percentile', 'formula'];
  const labels = three ? [s.min, s.mid, s.max] : [s.min, s.max];
  return (
    <div id={`${uid}-scale`} tabIndex={-1} className={`rc-cf-points${three ? ' is-three' : ''}`}>
      {points.map((pt, i) => (
        <PointRow key={i} label={labels[i] ?? ''} point={pt} kinds={kindsAt(i)} withColor idPrefix={`${uid}-scale-${i}`}
          onChange={(next) => onChange(points.map((x, j) => (j === i ? next : x)))} />
      ))}
    </div>
  );
}

function BarEditor({ bar, onChange, uid }: { bar: CfBar; onChange: (b: CfBar) => void; uid: string }) {
  const { t } = usePreferences();
  const s = t.sheets.condFormat;
  const patch = (x: Partial<CfBar>) => onChange({ ...bar, ...x });
  return (
    <div id={`${uid}-bar`} tabIndex={-1} className="rc-form">
      <div className="rc-cf-points">
        <PointRow label={s.min} point={bar.low} kinds={['auto', 'min', 'num', 'percent', 'percentile', 'formula']} withColor={false} idPrefix={`${uid}-low`}
          onChange={(low) => patch({ low })} />
        <PointRow label={s.max} point={bar.high} kinds={['auto', 'max', 'num', 'percent', 'percentile', 'formula']} withColor={false} idPrefix={`${uid}-high`}
          onChange={(high) => patch({ high })} />
      </div>
      <fieldset className="rc-cf-point">
        <legend className="rc-field__label">{s.barAppearance}</legend>
        <label className="rc-field">
          <span className="rc-field__label">{s.fill}</span>
          <select className="rc-input" value={bar.gradient ? 'gradient' : 'solid'} onChange={(e) => patch({ gradient: e.target.value === 'gradient' })}>
            <option value="gradient">{s.fills.gradient}</option>
            <option value="solid">{s.fills.solid}</option>
          </select>
        </label>
        <ColorField label={s.barColor} value={bar.color} optional={false} onChange={(c) => patch({ color: c ?? bar.color })} />
        <ColorField label={s.negativeColor} value={bar.negative} optional={false} onChange={(c) => patch({ negative: c ?? bar.negative })} />
        <label className="rc-field">
          <span className="rc-field__label">{s.axis}</span>
          <select className="rc-input" value={bar.axis} onChange={(e) => patch({ axis: e.target.value as CfBar['axis'] })}>
            {(['auto', 'middle', 'none'] as const).map((a) => <option key={a} value={a}>{s.axes[a]}</option>)}
          </select>
        </label>
      </fieldset>
      <label className="rc-check"><input type="checkbox" checked={!bar.show_value} onChange={(e) => patch({ show_value: !e.target.checked })} /> {s.showBarOnly}</label>
    </div>
  );
}

function IconsEditor({ icons, onChange, uid }: { icons: CfIcons; onChange: (x: CfIcons) => void; uid: string }) {
  const { t } = usePreferences();
  const s = t.sheets.condFormat;
  const n = iconCount(icons.set);
  const patch = (x: Partial<CfIcons>) => onChange({ ...icons, ...x });
  const setPoint = (k: number, x: Partial<CfThreshold>) => patch({ points: icons.points.map((pt, j) => (j === k ? { ...pt, ...x } : pt)) });
  const glyph = (i: number) => (icons.reverse ? n - 1 - i : i);
  return (
    <div id={`${uid}-icons`} tabIndex={-1} className="rc-form">
      <label className="rc-field">
        <span className="rc-field__label">{s.iconStyle}</span>
        <select className="rc-input" value={icons.set} onChange={(e) => {
          const set = e.target.value as IconSetName;
          patch({ set, points: iconCount(set) === n ? icons.points : defaultThresholds(set) });
        }}>
          {ICON_SETS.map((x) => <option key={x} value={x}>{s.iconSets[x]}</option>)}
        </select>
      </label>
      <CfIconRow set={icons.set} />
      <label className="rc-check"><input type="checkbox" checked={icons.reverse} onChange={(e) => patch({ reverse: e.target.checked })} /> {s.reverseIcons}</label>
      <label className="rc-check"><input type="checkbox" checked={!icons.show_value} onChange={(e) => patch({ show_value: !e.target.checked })} /> {s.showIconOnly}</label>
      <p className="rc-field__label">{s.iconRules}</p>
      <ol className="rc-cf-thresholds">
        {Array.from({ length: n }, (_, k) => n - 1 - k).map((i) => {
          const pt = i > 0 ? icons.points[i - 1] : undefined;
          const num = n - i;
          return (
            <li key={i} className="rc-cf-threshold">
              <CfIcon set={icons.set} i={glyph(i)} className="rc-cf-threshold__icon" />
              <span className="rc-cf-threshold__label">{interpolate(s.iconN, { n: num })}</span>
              {pt ? (
                <>
                  <span className="rc-list__meta">{s.whenValue}</span>
                  <select className="rc-input" aria-label={interpolate(s.thresholdOp, { n: num })} value={pt.gte ? 'gte' : 'gt'}
                    onChange={(e) => setPoint(i - 1, { gte: e.target.value === 'gte' })}>
                    <option value="gte">{s.gte}</option>
                    <option value="gt">{s.gtOp}</option>
                  </select>
                  <input className="rc-input" aria-label={interpolate(s.thresholdValue, { n: num })} value={pt.value} spellCheck={false} autoComplete="off"
                    onChange={(e) => setPoint(i - 1, { value: e.target.value })} />
                  <select className="rc-input" aria-label={interpolate(s.thresholdKind, { n: num })} value={pt.kind}
                    onChange={(e) => setPoint(i - 1, { kind: e.target.value as ThresholdKind })}>
                    {THRESHOLD_KINDS.map((k) => <option key={k} value={k}>{s.points[k]}</option>)}
                  </select>
                </>
              ) : <span className="rc-list__meta">{s.whenLess}</span>}
            </li>
          );
        })}
      </ol>
    </div>
  );
}
